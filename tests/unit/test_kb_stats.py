"""工作台统计的任务可见性规则：与任务列表同一口径。"""
import pytest

from app.api.kb import _task_visibility
from app.security import UserCtx


def _user(role: str, scope: tuple[str, ...]) -> UserCtx:
    return UserCtx(
        user_id="u-1",
        role=role,
        dept_id="d-1",
        dept_scope=scope,
        max_level=2,
    )


def test_clerk_sees_own_tasks():
    params: list[object] = []

    conditions = _task_visibility(_user("clerk", ("d-1",)), params)

    assert conditions == ["uploader_id = $1"]
    assert params == ["u-1"]


def test_manager_sees_department_tasks():
    params: list[object] = []

    conditions = _task_visibility(_user("manager", ("d-1", "d-2")), params, prefix="t.")

    assert conditions == ["t.dept_id = ANY($1::text[])"]
    assert params == [["d-1", "d-2"]]


def test_manager_with_global_scope_sees_all():
    params: list[object] = []

    conditions = _task_visibility(_user("manager", ("*",)), params)

    assert conditions == []
    assert params == []


def test_admin_sees_all():
    params: list[object] = []

    conditions = _task_visibility(_user("admin", ("*",)), params)

    assert conditions == []
    assert params == []


def test_placeholder_follows_existing_params():
    """调用方已有参数时，占位符要接着编号，避免 $1 重复。"""
    params: list[object] = ["drafting"]

    conditions = _task_visibility(_user("clerk", ("d-1",)), params)

    assert conditions == ["uploader_id = $2"]
    assert params == ["drafting", "u-1"]
