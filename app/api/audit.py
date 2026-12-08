"""审计查询接口：只读，Manager 限本部门，Admin 全局。"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from .. import db
from ..errors import AppError
from ..schemas.audit import AuditItem, AuditPage
from ..security import UserCtx, get_current_user

router = APIRouter(tags=["audit"])


@router.get("/v1/audit", response_model=AuditPage)
async def query_audit(
    user_id: str | None = None,
    action: str | None = None,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    page: int = 1,
    size: int = 20,
    user: UserCtx = Depends(get_current_user),
) -> AuditPage:
    """按用户、动作、时间范围查询；Manager 只能看到本部门记录。"""
    role = user.role.lower()
    if role not in ("manager", "admin"):
        raise AppError(403, "ERR_FORBIDDEN", "当前角色无审计查询权限")
    if page < 1:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "page 必须大于 0")
    if not 1 <= size <= 100:
        raise AppError(400, "ERR_INVALID_ARGUMENT", "size 必须在 1-100 之间")

    pool = db.get_pool()
    if pool is None:
        raise AppError(503, "ERR_DB_UNAVAILABLE", "数据库未就绪")

    params: list[object] = []
    conditions: list[str] = []

    # 审计范围就是数据范围：Manager 只看本部门
    if role == "manager":
        params.append(user.dept_id)
        conditions.append(f"dept_id = ${len(params)}")
    if user_id:
        params.append(user_id)
        conditions.append(f"user_id = ${len(params)}")
    if action:
        params.append(action)
        conditions.append(f"action = ${len(params)}")
    if from_:
        params.append(from_)
        conditions.append(f"created_at >= ${len(params)}")
    if to:
        params.append(to)
        conditions.append(f"created_at < ${len(params)}")

    where = " AND ".join(conditions) if conditions else "TRUE"
    params.extend([size, (page - 1) * size])

    rows = await pool.fetch(
        f"""SELECT user_id, role, dept_id, action, request_id,
                   retrieved_doc_ids, latency_ms, degraded, result_status,
                   created_at, COUNT(*) OVER() AS total
              FROM audit_log
             WHERE {where}
             ORDER BY created_at DESC
             LIMIT ${len(params) - 1} OFFSET ${len(params)}""",
        *params,
    )

    total = int(rows[0]["total"]) if rows else 0
    items = [
        AuditItem(
            user_id=row["user_id"],
            role=row["role"],
            dept_id=row["dept_id"],
            action=row["action"],
            request_id=row["request_id"],
            retrieved_doc_ids=(
                [str(doc_id) for doc_id in row["retrieved_doc_ids"]]
                if row["retrieved_doc_ids"]
                else None
            ),
            latency_ms=row["latency_ms"],
            degraded=row["degraded"],
            result_status=row["result_status"],
            created_at=row["created_at"].isoformat(),
        )
        for row in rows
    ]
    return AuditPage(total=total, page=page, size=size, items=items)
