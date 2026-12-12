import pytest
from fastapi.testclient import TestClient

from app.main import app, health


def test_health_has_the_service_name_and_status() -> None:
    status = health()

    assert status.status == "ok"
    assert status.service == "Starter API"


@pytest.mark.integration
def test_health_returns_json_without_authentication() -> None:
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"service": "Starter API", "status": "ok"}


@pytest.mark.integration
def test_health_rejects_mutating_requests() -> None:
    response = TestClient(app).post("/api/health")

    assert response.status_code == 405
