"""入库任务可见性：本人、本部门管理员、全局管理员三类边界。"""
from app.security import UserCtx
from app.services.task_access import can_view_task


def _user(**overrides) -> UserCtx:
    base = {
        "user_id": "u1",
        "role": "Clerk",
        "dept_id": "dept_A",
        "dept_scope": ("dept_A",),
        "max_level": 2,
    }
    base.update(overrides)
    return UserCtx(**base)


def test_owner_can_view():
    assert can_view_task(_user(), uploader_id="u1", dept_id="dept_A")


def test_other_clerk_cannot_view():
    assert not can_view_task(_user(user_id="u2"), uploader_id="u1", dept_id="dept_A")


def test_manager_can_view_same_dept():
    user = _user(user_id="u2", role="Manager", dept_scope=("dept_A", "dept_B"))
    assert can_view_task(user, uploader_id="u1", dept_id="dept_A")


def test_manager_cannot_view_out_of_scope():
    user = _user(user_id="u2", role="Manager", dept_scope=("dept_B",))
    assert not can_view_task(user, uploader_id="u1", dept_id="dept_A")


def test_admin_global_scope():
    user = _user(user_id="u9", role="Admin", dept_scope=("*",))
    assert can_view_task(user, uploader_id="u1", dept_id="dept_Z")


def test_reviewer_is_not_task_manager():
    user = _user(user_id="u3", role="Reviewer", dept_scope=("dept_A", "dept_B"))
    assert not can_view_task(user, uploader_id="u1", dept_id="dept_A")
