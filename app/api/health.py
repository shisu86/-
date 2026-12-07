"""健康检查：/healthz 只证明进程存活，/readyz 检查依赖。"""
from fastapi import APIRouter, Response

from .. import db, redis_client

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(response: Response) -> dict:
    checks: dict[str, str] = {}
    ok = True

    pool = db.get_pool()
    if pool is None:
        checks["postgres"] = "not_initialized"
        ok = False
    else:
        try:
            await pool.fetchval("SELECT 1")
            checks["postgres"] = "ok"
        except Exception:
            checks["postgres"] = "error"
            ok = False

    rds = redis_client.get_redis()
    if rds is None:
        checks["redis"] = "not_initialized"
        ok = False
    else:
        try:
            await rds.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"
            ok = False

    if not ok:
        response.status_code = 503
    return {"status": "ok" if ok else "degraded", "checks": checks}
