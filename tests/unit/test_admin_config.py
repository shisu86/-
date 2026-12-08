"""配置接口的入参校验：白名单与类型。"""
import pytest

from app.api.admin import _validate
from app.errors import AppError


def test_rejects_unknown_key():
    with pytest.raises(AppError) as exc:
        _validate({"unknown_key": 1})

    assert exc.value.status_code == 422


def test_rejects_wrong_type():
    with pytest.raises(AppError):
        _validate({"top_k_vec": "30"})


def test_rejects_bool_as_int():
    # bool 是 int 的子类，必须显式拒绝，避免 True 被当成 1 写进配置
    with pytest.raises(AppError):
        _validate({"top_k_vec": True})


def test_accepts_known_keys():
    _validate(
        {
            "top_k_vec": 30,
            "temperature": 0.3,
            "degrade_enabled": False,
            "llm_model": "qwen2.5-7b-instruct",
        }
    )
