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


def test_every_response_carries_security_headers():
    response = TestClient(create_app()).get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy


def test_api_docs_page_is_left_without_a_content_policy():
    response = TestClient(create_app()).get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_built_frontend_is_served_and_api_routes_still_win(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>app</title>", encoding="utf-8")
    (tmp_path / "app.js").write_text("console.log(1)", encoding="utf-8")
    client = TestClient(create_app(frontend_dist=tmp_path))
    assert "<title>app</title>" in client.get("/").text
    assert client.get("/app.js").status_code == 200
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/missing.js").status_code == 404


def test_without_a_build_the_api_runs_and_root_is_not_found(tmp_path):
    client = TestClient(create_app(frontend_dist=tmp_path))
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 404
