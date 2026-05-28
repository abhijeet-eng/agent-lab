from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def test_ask_endpoint_plans_then_replays(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("TEMPORAL_ADDRESS", "localhost:1")
    get_settings.cache_clear()
    app = create_app()

    with TestClient(app) as client:
        headers = {"x-api-key": "dev-api-key"}
        first = client.post(
            "/ask?wait=true",
            headers=headers,
            json={"query": "Analyze yield excursion for tool T123 for last 24 hours", "user_id": "demo-user"},
        )
        second = client.post(
            "/ask?wait=true",
            headers=headers,
            json={"query": "Analyze yield excursion for tool T456 for last 7 days", "user_id": "demo-user"},
        )
        blocked = client.post(
            "/ask?wait=true",
            headers=headers,
            json={"query": "Compare T123 and T456 yield excursions for last 24 hours", "user_id": "demo-user"},
        )

    assert first.status_code == 200
    assert first.json()["mode"] == "planned"
    assert second.status_code == 200
    assert second.json()["mode"] == "replayed"
    assert second.json()["bound_params"] == {"tool_id": "T456", "time_range": "last 7 days"}
    assert blocked.status_code == 200
    assert blocked.json()["mode"] == "planned"


def test_ask_defaults_to_async_run(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("TEMPORAL_ADDRESS", "localhost:1")
    get_settings.cache_clear()
    app = create_app()

    with TestClient(app) as client:
        headers = {"x-api-key": "dev-api-key"}
        response = client.post(
            "/ask",
            headers=headers,
            json={"query": "Analyze yield excursion for tool T123 for last 24 hours", "user_id": "demo-user"},
        )
        body = response.json()
        detail = client.get(f"/runs/{body['request_id']}", headers=headers)

    assert response.status_code == 202
    assert body["status"] == "queued"
    assert body["status_url"] == f"/runs/{body['request_id']}"
    assert detail.status_code == 200
    assert detail.json()["run"]["request_id"] == body["request_id"]


def test_production_mode_fails_closed_without_dependencies(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("STRICT_RUNTIME", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:1/missing")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    monkeypatch.setenv("TEMPORAL_ADDRESS", "localhost:1")
    get_settings.cache_clear()
    app = create_app()

    with TestClient(app) as client:
        response = client.post(
            "/ask",
            headers={"x-api-key": "dev-api-key"},
            json={"query": "Analyze yield excursion for tool T123 for last 24 hours", "user_id": "demo-user"},
        )

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "blocked"
    assert "postgres" in body["failed_gates"]
