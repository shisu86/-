"""入库任务的可见性判定。

规则（docs/05 接口契约 3.2）：任务创建人本人，或本部门管理员可查；
管理员按 JWT 下发的 dept_scope 判断，不自行计算组织层级。
"""
from ..security import UserCtx

# 可查看他人任务的角色标识（JWT 中的 role 值）
TASK_MANAGER_ROLES = frozenset({"manager", "admin"})


def can_view_task(
    user: UserCtx,
    *,
    uploader_id: str,
    dept_id: str,
) -> bool:
    """本人直接放行；管理角色还须任务科室落在其可读范围内。"""
    if user.user_id == str(uploader_id):
        return True
    if user.role.lower() not in TASK_MANAGER_ROLES:
        return False
    return "*" in user.dept_scope or dept_id in user.dept_scope
