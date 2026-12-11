import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import demo, extract, main
from app.ingest import Message

ORIGIN = "https://demo.example.test"
HEADERS = {"Origin": ORIGIN, "X-Relay-Request": "1"}
API = "/api/v1"
TASK = "Implement deployment retries."


@pytest.fixture
def public(monkeypatch, tmp_path):
    monkeypatch.setenv("RELAY_MODE", "demo")
    monkeypatch.setenv("RELAY_WEB_ORIGIN", ORIGIN)
    monkeypatch.delenv("RELAY_SHARE_BROWSER", raising=False)
    monkeypatch.setattr(main, "DATA", tmp_path / "demo")
    with TestClient(main.app, base_url=ORIGIN, headers=HEADERS) as browser:
        yield browser, main.app.state.demo


def start(client):
    response = client.post(API + "/session")
    assert response.status_code == 200, response.text
    return response


def imported(client):
    response = client.post(API + "/conversations/import", json={
        "title": "Visitor upload", "text": "User: We must use PostgreSQL for retry persistence."
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_demo_isolation_and_temporary_lifetime(public, monkeypatch):
    one, store = public
    assert one.get(API + "/conversations").status_code == 401
    assert one.post(API + "/session", headers={"Origin": "https://other.example"}).status_code == 403
    assert one.post(API + "/session", headers={"X-Relay-Request": "untrusted"}).status_code == 403
    cookie = start(one).headers["set-cookie"]
    for flag in ("Secure", "HttpOnly", "SameSite=strict", "Path=/", "Max-Age="):
        assert flag in cookie
    assert "Domain=" not in cookie
    assert len(one.get(API + "/conversations").json()) == 2
    first_token = one.cookies[demo.COOKIE]
    assert start(one).headers.get("set-cookie") is None

    options = {"conversation_id": imported(one), "task": TASK}
    conversation = API + "/conversations/" + options["conversation_id"]
    package = one.post(API + "/context/generate", json=options).json()
    assert not package["diagnostics"]["cache_hit"]
    assert one.post(API + "/context/generate", json=options).json()["diagnostics"]["cache_hit"]
    export = API + "/context/" + package["id"]
    assert one.get(export + "/export").status_code == 200

    monkeypatch.setattr(main, "fetch_share", lambda key: (
        "Public fixture", [Message(id="one", role="user", content="Use a documented retry policy.", order=0)], {}
    ))
    link = {"url": "https://chatgpt.com/share/12345678-1234-1234-1234-123456789abc"}
    # A successful shared import is recorded in this visitor's database only.
    preview = one.post(API + "/conversations/import-link", json=link)
    assert preview.status_code == 200, preview.text
    link.update(preview=False, preview_digest=preview.json()["preview_digest"])
    assert one.post(API + "/conversations/import-link", json=link).status_code == 200
    assert one.post(API + "/conversations/import-link", json=link).status_code == 409

    # Use an independent cookie jar with the existing server lifespan.
    two = TestClient(main.app, base_url=ORIGIN, headers=HEADERS)
    try:
        start(two)
        assert two.cookies[demo.COOKIE] != first_token
        assert len(two.get(API + "/conversations").json()) == 2
        for path in (conversation, conversation + "/records", export, export + "/sources", export + "/export"):
            assert two.get(path).status_code == 404
        assert two.patch(export, json={"record_id": "unknown", "exclude": True}).status_code == 404
        assert two.delete(conversation).status_code == 404
        assert two.post(conversation + "/index", json={}).status_code == 404
        assert two.get(API + "/context").json() == []
        assert two.post(API + "/context/generate", json=options).status_code == 404
        assert two.post(API + "/conversations/import-link", json=link).status_code == 200
        options["conversation_id"] = imported(two)
        assert not two.post(API + "/context/generate", json=options).json()["diagnostics"]["cache_hit"]

        directory = store.acquire(first_token)
        assert directory is not None
        index = directory / "indexes" / "test-index"
        index.mkdir(parents=True)
        (index / "vectors.faiss").write_bytes(b"synthetic")
        with closing(sqlite3.connect(store.directory / "control.sqlite3")) as db, db:
            db.execute("UPDATE sessions SET expires=0 WHERE id=?", (directory.name,))
        assert one.get(conversation).status_code == 401
        store.sweep()
        assert directory.exists()  # In-flight requests retain their lease until completion.
        store.release(directory)
        store.sweep()
        assert not directory.exists()
        assert two.get(API + "/conversations").status_code == 200
    finally:
        two.close()


@pytest.mark.parametrize(("limit", "same_session", "same_ip"), [
    ("PER_SESSION", True, True), ("PER_IP", False, True), ("GLOBAL", False, False),
])
def test_generation_limits(public, monkeypatch, limit, same_session, same_ip):
    one, _ = public
    monkeypatch.setenv("RELAY_TRUST_EDGE", "1")
    monkeypatch.setenv("RELAY_DEMO_GENERATION_" + limit, "1")
    start(one)
    first = imported(one)
    assert one.post(API + "/context/generate", json={"conversation_id": first, "task": TASK}).status_code == 201
    if not same_session:
        one.cookies.clear()
        start(one)
        first = imported(one)
    headers = {"X-Relay-Client-IP": "203.0.113.48"} if not same_ip else {}
    response = one.post(API + "/context/generate", json={"conversation_id": first, "task": TASK}, headers=headers)
    assert response.status_code == 429


@pytest.mark.parametrize("quota", ["REQUESTS", "TOKENS"])
def test_provider_quota_falls_back_without_contacting_provider(public, monkeypatch, quota):
    client, _ = public
    secret = "gsk_private-demo-credential"
    monkeypatch.setenv("RELAY_GROQ_KEY", secret)
    monkeypatch.setenv("RELAY_GROQ_MODEL", "configured-model")
    monkeypatch.setenv("RELAY_DEMO_PROVIDER_" + quota, "0")
    monkeypatch.setattr(extract.httpx, "post", lambda *args, **kwargs: pytest.fail("quota must precede HTTP"))
    start(client)
    body = {"conversation_id": imported(client), "task": TASK,
            "options": {"provider": "groq", "model": "visitor-model", "external_consent": True}}
    response = client.post(API + "/context/generate", json=body)
    assert response.status_code == 201, response.text
    diagnostics = response.json()["diagnostics"]
    assert diagnostics["executed_provider"] == "offline"
    assert diagnostics["fallback_occurred"] and "quota" in diagnostics["fallback_reason"]
    assert diagnostics["attempted_model"] == "configured-model"
    assert diagnostics["request_count"] == 0
    assert not any(field.startswith("_") for field in diagnostics)
    settings = client.get(API + "/settings")
    assert settings.json()["demo"] and not settings.json()["browser_import"]
    invalid = client.post(API + "/context/generate", json={"budget": secret})
    assert invalid.status_code == 422 and secret not in invalid.text
    assert secret not in settings.text + response.text + json.dumps(dict(settings.headers))


def test_admin_paths_and_input_limits(public):
    client, _ = public
    assert client.get(API + "/evaluation/long-quality-offline").status_code == 200
    assert client.get(API + "/evaluation/private-id/export").status_code == 403
    assert client.post(API + "/evaluation/run", json={}).status_code == 403
    start(client)
    assert client.patch(API + "/context/unknown", content=b"x" * 524_289).status_code == 413
    assert client.post(API + "/conversations/import", json={"text": "x" * 60_001}).status_code == 413


def test_provider_reservation_persists(public, monkeypatch):
    _, store = public
    monkeypatch.setenv("RELAY_DEMO_PROVIDER_REQUESTS", "1")
    body = {"max_completion_tokens": 128, "messages": []}
    store.reserve_provider(body)
    with pytest.raises(extract.QuotaStop):
        demo.Demo(store.directory).reserve_provider(body)
