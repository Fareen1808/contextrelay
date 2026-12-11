import pytest
from fastapi.testclient import TestClient

from app import main

ORIGIN = "https://demo.vercel.app"
KEY = "3" * 64
AUTH = {"x-relay-proxy-key": KEY, "x-relay-client-ip": "192.0.2.1"}
MUTATION = {**AUTH, "Origin": ORIGIN, "x-relay-request": "1"}
API = "/api/v1"


@pytest.fixture
def render(monkeypatch, tmp_path):
    monkeypatch.setenv("RELAY_PROFILE", "render")
    monkeypatch.setenv("RELAY_MODE", "private")  # The hosted profile always uses demo isolation.
    monkeypatch.setenv("RELAY_PROXY_KEY", KEY)
    monkeypatch.setenv("RELAY_WEB_ORIGIN", ORIGIN)
    monkeypatch.setenv("RELAY_SHARE_BROWSER", "true")
    monkeypatch.setenv("RELAY_RENDER_EMBEDDINGS", "bm25")
    monkeypatch.setattr(main, "DATA", tmp_path)
    with TestClient(main.app, base_url=ORIGIN) as browser:
        yield browser


def test_render_blocks_direct_access_and_preserves_demo_limits(render):
    for path in ("/settings", "/conversations", "/evaluation/long-quality-offline"):
        assert render.get(API + path, headers={"x-relay-client-ip": "192.0.2.1"}).status_code == 403
    assert render.get("/health").status_code == 200
    assert render.get(API + "/settings", headers={**AUTH, "x-relay-proxy-key": "4" * 64}).status_code == 403
    assert render.get(API + "/settings", headers={**AUTH, "x-relay-client-ip": "192.0.2.1, 192.0.2.2"}).status_code == 403
    assert render.post(API + "/session", headers=AUTH).status_code == 403
    assert render.post(API + "/session", headers=MUTATION).status_code == 200
    assert render.get(API + "/conversations").status_code == 403  # The browser cookie is insufficient.
    assert render.get(API + "/evaluation/long-quality-offline", headers=AUTH).status_code == 200
    assert render.post(API + "/evaluation/run", headers=MUTATION, json={}).status_code == 403
    settings = render.get(API + "/settings", headers=AUTH).json()
    assert settings["demo"] and settings["ephemeral_host"]
    assert not settings["browser_import"] and not settings["neural_retrieval"]
    rows = render.get(API + "/conversations", headers=AUTH).json()
    request = {"conversation_id": rows[0]["id"], "task": "Finish implementing the API."}
    response = render.post(API + "/context/generate", headers=MUTATION,
                           json={**request, "options": {"strategy": "hybrid"}})
    assert response.status_code == 201, response.text
    package = response.json()
    assert package["metrics"]["strategy"] == "bm25"
    assert package["diagnostics"]["requested_retrieval_strategy"] == "hybrid"
    assert package["diagnostics"]["retrieval_fallback_reason"]
    assert package["diagnostics"]["embedding_backend"] is None
    assert KEY not in response.text
    assert render.post(API + "/context/generate", headers=MUTATION, json={
        **request, "options": {"provider": "groq", "synthesis": True, "external_consent": True},
    }).status_code == 403
    assert render.post(API + "/conversations/import", headers=MUTATION,
                       json={"text": "User: " + "é" * 12_000}).status_code == 413
    assert render.post(API + "/conversations/import", headers=MUTATION,
                       content=b"x" * (128 * 1024 + 1)).status_code == 413


def test_render_honors_authenticated_ip_and_resets_stale_cookie(render, monkeypatch):
    monkeypatch.setenv("RELAY_DEMO_SESSION_PER_IP", "1")
    assert render.post(API + "/session", headers=MUTATION).status_code == 200
    render.cookies.clear()
    render.cookies.set("__Host-contextrelay", "x" * 43)
    assert render.post(API + "/session", headers={**MUTATION, "X-Forwarded-For": "192.0.2.2"}).status_code == 429
    new = render.post(API + "/session", headers={**MUTATION, "x-relay-client-ip": "192.0.2.2"})
    assert new.status_code == 200 and new.json()["reset"]
