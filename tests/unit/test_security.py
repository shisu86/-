import time

import jwt
import pytest

from app import security
from app.settings import settings


def _token(private_pem: bytes, **overrides) -> str:
    payload = {
        "sub": "u1001",
        "role": "clerk",
        "dept_id": "dept_A",
        "dept_scope": ["dept_A", "dept_B"],
        "max_level": 2,
        "iss": "gov-auth",
        "aud": "gov-ai",
        "exp": int(time.time()) + 300,
    }
    payload.update(overrides)
    return jwt.encode(payload, private_pem, algorithm="RS256")


@pytest.fixture
def configured(rsa_keys, monkeypatch):
    _, pub_path = rsa_keys
    monkeypatch.setattr(settings, "jwt_public_key_path", pub_path)
    monkeypatch.setattr(settings, "jwt_issuer", "gov-auth")
    monkeypatch.setattr(settings, "jwt_audience", "gov-ai")
    security.reset_public_key()
    yield
    security.reset_public_key()


def test_decode_ok(rsa_keys, configured):
    private_pem, _ = rsa_keys
    ctx = security.decode_token(_token(private_pem))
    assert ctx.user_id == "u1001"
    assert ctx.role == "clerk"
    assert ctx.dept_scope == ("dept_A", "dept_B")
    assert ctx.max_level == 2


def test_decode_expired(rsa_keys, configured):
    private_pem, _ = rsa_keys
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_token(_token(private_pem, exp=int(time.time()) - 10))


def test_decode_wrong_audience(rsa_keys, configured):
    private_pem, _ = rsa_keys
    with pytest.raises(jwt.InvalidAudienceError):
        security.decode_token(_token(private_pem, aud="other"))


def test_decode_wrong_key(rsa_keys, configured, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_pem = other.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_token(_token(other_pem))
