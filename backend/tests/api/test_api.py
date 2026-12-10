from fastapi.testclient import TestClient

from cobolstudio.api.app import app


def test_health():
    res = TestClient(app).get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_health_reports_gemini_via_roar_gateway(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ROAR_API_KEY", "k")
    monkeypatch.setenv("ROAR_BASE_URL", "https://gw.example/v1")
    assert TestClient(app).get("/api/health").json()["gemini"] is True
