from fastapi.testclient import TestClient

from app.main import create_app


def test_health_endpoint():
    client = TestClient(create_app())
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_config_status_never_leaks_secret_values(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IQ_SSID", "leak-canary-ssid-value")
    monkeypatch.setenv("IQ_PASSWORD", "leak-canary-password")
    monkeypatch.setenv("MARKET_DATA_ENABLED", "false")  # pin the flag, independent of .env
    from app.config import get_settings

    get_settings.cache_clear()
    client = TestClient(create_app())
    body = client.get("/api/config/status").text
    assert "leak-canary-ssid-value" not in body
    assert "leak-canary-password" not in body
    assert '"market_data_enabled":false' in body.replace(" ", "")
    get_settings.cache_clear()
