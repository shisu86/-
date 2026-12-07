from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import AppError, app_error_handler


def _client_with_boom() -> TestClient:
    test_app = FastAPI()
    test_app.add_exception_handler(AppError, app_error_handler)

    @test_app.get("/boom")
    async def boom():
        raise AppError(403, "ERR_FORBIDDEN", "无权访问")

    return TestClient(test_app)


def test_app_error_structure():
    with _client_with_boom() as client:
        resp = client.get("/boom")
    assert resp.status_code == 403
    body = resp.json()
    assert body["code"] == "ERR_FORBIDDEN"
    assert body["message"] == "无权访问"
    assert "trace_id" in body
