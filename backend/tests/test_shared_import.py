import json
import os
import socket

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient

from app import shared_import as share
from app.main import app

KEY = "62ad74cc-1338-8001-8271-1160b5cf3c32"
URL = "https://chatgpt.com/share/" + KEY
ROWS = [
    {"id": "u1", "author": {"role": "user"}, "content": {"parts": ["Use widget_id. Email team@example.com."]}},
    {"id": "a1", "author": {"role": "assistant"}, "content": {"parts": ["```python\nwidget_id = 42\n```"]}},
]


def stream_page():
    table = []

    def put(value):
        index = len(table)
        table.append(None)
        if isinstance(value, dict):
            value = {f"_{put(key)}": put(child) for key, child in value.items()}
        elif isinstance(value, list):
            value = [put(child) for child in value]
        table[index] = value
        return index

    put({"loaderData": {"routes/share": {"serverResponse": {"data": {
        "title": "Widget design", "linear_conversation": [{"message": row} for row in ROWS],
    }}}}})
    data = json.dumps(table)
    split = len(data) // 2
    return "".join(f"<script>window.__reactRouterContext.streamController.enqueue({json.dumps(part)})</script>"
                   for part in (data[:split], data[split:]))


def test_structured_and_html_fallback():
    title, messages = share.parse_share_page(stream_page())
    assert title == "Widget design"
    assert [(m.role, m.order) for m in messages] == [("user", 0), ("assistant", 1)]
    assert messages[1].content == ROWS[1]["content"]["parts"][0]
    html = '<meta property="og:title" content="Widget"><article data-message-author-role="assistant">' \
           '<p>A &lt; B</p><pre><code>widget_id = 42\n  send()</code></pre><script>evil()</script></article>'
    title, messages = share.parse_share_page(html)
    assert title == "Widget"
    assert "A < B" in messages[0].content
    assert "widget_id = 42\n  send()" in messages[0].content
    assert "evil()" not in messages[0].content


@pytest.mark.parametrize("url", [
    "http://chatgpt.com/share/" + KEY, "https://chatgpt.com.example.com/share/" + KEY,
    "https://localhost/share/" + KEY, "https://127.0.0.1/share/" + KEY,
    "https://chatgpt.com/c/" + KEY, "https://chatgpt.com:443/share/" + KEY,
    "https://example.com@chatgpt.com/share/" + KEY, URL + "?next=https://example.com",
    URL + "%2f..", URL + "#fragment",
])
def test_rejects_nonpublic_url_forms(url):
    with pytest.raises(share.ShareError, match="public"):
        share.share_id(url)


def test_dns_checks_all_answers_and_normalizes_mapped_ips():
    def record(ip):
        return (socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443))

    assert [str(ip) for ip in share.public_addresses([record("1.1.1.1")])] == ["1.1.1.1"]
    for private in ("127.0.0.1", "10.1.2.3", "::1", "169.254.169.254", "::ffff:10.1.2.3"):
        with pytest.raises(share.ShareError, match="unavailable network"):
            share.public_addresses([record("1.1.1.1"), record(private)])


@pytest.mark.parametrize(("status", "headers", "expected"), [
    (302, {"location": "https://example.com"}, 404),
    (403, {}, 404), (410, {}, 404), (429, {}, 429),
    (200, {"content-type": "text/html", "content-length": "8000001"}, 413),
    (200, {"content-type": "text/html", "content-encoding": "gzip"}, 422),
])
def test_bounded_response_and_redirect_handling(status, headers, expected):
    with pytest.raises(share.ShareError) as error:
        anyio.run(share.read_page, httpx.Response(status, headers=headers))
    assert error.value.status == expected


def test_pipeline_preview_redaction_duplicate_and_generation(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "fetch_share", lambda key: (*share.parse_share_page(stream_page()), {}))
    with TestClient(app) as client:
        endpoint = "/api/v1/conversations/import-link"
        preview = client.post(endpoint, json={"url": URL + "/", "redact": True}).json()
        assert preview["id"] is None and preview["title"] == "Widget design"
        assert preview["message_count"] == 2 and preview["original_tokens"] > 0
        assert "[REDACTED]" in preview["messages"][0]["content"]
        assert client.post(endpoint, json={"url": URL, "preview": False}).status_code == 409
        request = {"url": URL, "preview": False, "preview_digest": preview["preview_digest"]}
        assert client.post(endpoint, json={**request, "redact": False}).status_code == 409
        imported = client.post(endpoint, json=request)
        assert imported.status_code == 200
        key = imported.json()["id"]
        assert client.post(endpoint, json={"url": URL.upper()}).status_code == 409
        assert client.post(endpoint, json={"url": URL[:-1] + "a"}).status_code == 409
        package = client.post("/api/v1/context/generate", json={"task": "Continue widget implementation", "conversation_id": key})
        assert package.status_code == 201 and "widget_id" in package.json()["preview"]
        assert client.delete("/api/v1/conversations/" + key).status_code == 204
        assert client.post(endpoint, json={"url": URL}).status_code == 200


def test_shared_import_with_live_groq_and_hybrid(monkeypatch):
    from app import main

    if os.getenv("RELAY_TEST_GROQ") != "1" or not all(main.provider_settings("groq")):
        pytest.skip("Requires explicitly enabled live Groq integration")
    if os.getenv("RELAY_TEST_NEURAL") != "1":
        pytest.skip("Requires a cached embedding model")

    monkeypatch.setattr(main, "fetch_share", lambda key: (*share.parse_share_page(stream_page()), {}))
    with TestClient(app) as client:
        endpoint = "/api/v1/conversations/import-link"
        preview = client.post(endpoint, json={"url": URL})
        import_response = client.post(endpoint, json={
            "url": URL, "preview": False, "preview_digest": preview.json()["preview_digest"],
        })
        assert import_response.status_code == 200
        package = client.post("/api/v1/context/generate", json={
            "conversation_id": import_response.json()["id"], "task": "Continue widget implementation",
            "options": {"provider": "groq", "external_consent": True, "strategy": "hybrid"},
        })
        assert package.status_code == 201
        result = package.json()
        assert result["diagnostics"]["executed_provider"] == "groq", result["diagnostics"]
        assert result["diagnostics"]["retrieval_strategy"] == "hybrid"
        assert "FAISS" in result["diagnostics"]["embedding_backend"]
        assert "widget_id" in result["preview"]
        assert client.delete("/api/v1/conversations/" + import_response.json()["id"]).status_code == 204


def test_metadata_preview_uses_optional_browser_and_reports_diagnostics(monkeypatch):
    from pathlib import Path

    async def lightweight(key):
        assert key == KEY
        return '<html><meta property="og:title" content="Social preview"></html>'

    async def rendered(key):
        assert key == KEY
        return (Path(__file__).parent / "fixtures/octane-sanitized.html").read_text()

    monkeypatch.setattr(share, "fetch_page", lightweight)
    monkeypatch.setattr(share, "fetch_rendered", rendered)
    monkeypatch.setenv("RELAY_SHARE_BROWSER", "1")
    _, messages, diagnostics = share.fetch_share(KEY)
    assert len(messages) == 8 and diagnostics["user_count"] == diagnostics["assistant_count"] == 4
    assert diagnostics["fetch_method"] == "playwright" and diagnostics["parse_method"] == "json+dom"
    assert diagnostics["completeness"] == "complete"
    monkeypatch.setenv("RELAY_SHARE_BROWSER", "0")
    with pytest.raises(share.ShareError) as error:
        share.fetch_share(KEY)
    assert error.value.diagnostics["fetch_method"] == "httpx"
    assert "disabled" in error.value.diagnostics["failure_reason"]
