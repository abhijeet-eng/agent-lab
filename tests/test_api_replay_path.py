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
            "/ask",
            headers=headers,
            json={"query": "Analyze yield excursion for tool T123 for last 24 hours", "user_id": "demo-user"},
        )
        second = client.post(
            "/ask",
            headers=headers,
            json={"query": "Analyze yield excursion for tool T456 for last 7 days", "user_id": "demo-user"},
        )
        blocked = client.post(
            "/ask",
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
