from fastapi.testclient import TestClient

from desk.app import app

client = TestClient(app)


def test_healthz() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_is_mobile_ready() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert 'name="viewport"' in response.text
