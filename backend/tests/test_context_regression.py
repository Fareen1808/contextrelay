import os

import pytest
from fastapi.testclient import TestClient

from app.context import Options, export_counts, generate, prepare, render, resolve
from app.extract import build_records, provider_settings
from app.ingest import parse
from app.main import app

TRANSCRIPT = """User: I want to build a job tracking application using Spring Boot and Java 21.
Assistant: We can use PostgreSQL for persistence and JWT for authentication.
User: Yes, use PostgreSQL and JWT. All services must be free.
Assistant: We can also introduce Redis for caching.
User: Do not use Redis for now. Also, switch from Java 21 to Java 17 because of dependency compatibility.
Assistant: Understood. Java 17 will be used.
User: Registration and login are implemented, but protected endpoints return HTTP 403.
Assistant: We need to investigate the Spring Security filter chain and JWT authorization.
User: Keep the existing API contracts unchanged."""


def assert_context(package):
    records = package["records"]

    def has(phrase, status, category=None, authority=None):
        return any(phrase.casefold() in item["statement"].casefold() and item["status"] == status
                   and (category is None or item["category"] == category)
                   and (authority is None or item["authority"] == authority) for item in records)

    assert has("PostgreSQL for persistence", "confirmed")
    assert has("JWT for authentication", "confirmed")
    assert has("Java 17", "confirmed", "decision")
    assert has("Java 21", "superseded")
    assert not has("Java 21", "confirmed")
    assert has("Redis", "rejected")
    assert not has("Redis", "proposed")
    assert has("must be free", "confirmed", "constraint")
    assert has("API contracts unchanged", "confirmed", "constraint")
    assert has("Registration and login", "confirmed", "implementation", "user")
    assert has("HTTP 403", "pending", "error")
    assert has("investigate the Spring Security filter chain", "proposed", "next_step")
    assert "Java 21" not in package["preview"]
    assert "Java 17" in package["preview"]
    assert "## User-reported implementation" in package["preview"]


@pytest.mark.parametrize("provider", ["offline", "groq"])
def test_context_regression(provider):
    if provider == "groq" and (os.getenv("RELAY_TEST_GROQ") != "1" or not all(provider_settings(provider))):
        pytest.skip("Opt in to the live Groq test with configured credentials")
    with TestClient(app) as client:
        key = client.post("/api/v1/conversations/import", json={"text": TRANSCRIPT}).json()["id"]
        request = {"task": "Continue implementing the application", "conversation_id": key,
                   "budget": 2000, "options": {"provider": provider, "external_consent": provider == "groq"}}
        response = client.post("/api/v1/context/generate", json=request)
        assert response.status_code == 201
        package = response.json()
        diagnostics = package["diagnostics"]
        assert diagnostics["requested_provider"] == diagnostics["executed_provider"] == provider, diagnostics
        assert not diagnostics["fallback_occurred"]
        assert diagnostics["retrieval_strategy"] == "bm25"
        assert diagnostics["embedding_backend"] is None
        assert_context(package)
        if provider == "groq":
            assert diagnostics["executed_model"] and diagnostics["llm_latency_ms"] > 0
            assert diagnostics["token_usage"]["total_tokens"] > 0
        else:
            assert diagnostics["llm_latency_ms"] == 0
            request["options"]["detailed_provenance"] = True
            detailed = client.post("/api/v1/context/generate", json=request).json()
            assert detailed["diagnostics"]["cache_hit"]
            assert "Superseded decisions" in detailed["preview"]
            assert "m2" in detailed["preview"] and "m3" in detailed["preview"]


def test_neighbouring_acknowledgment_and_ambiguous_suggestions():
    messages, *_ = parse(
        "Assistant: We could deploy with containers.\nUser: Sounds good.\n"
        "Assistant: We could use NATS.\nUser: No thanks.\nAssistant: We could use email for alerts.",
        "text",
    )
    records = resolve(build_records(messages, "offline", ""), messages=messages)
    assert [r.status for r in records] == ["confirmed", "rejected", "proposed"]
    assert records[0].source_message_ids == ["m1", "m2"]
    assert records[1].resolution_evidence == {"m4": "No thanks."}


def test_unresolved_conflict_is_not_exported_as_active(tmp_path):
    messages, *_ = parse("User: Use Python 3.11.\nUser: Use Python 3.12.", "text")
    options = Options()
    messages, records = prepare(messages, options)
    selected, *_ = generate("Configure Python", messages, records, 1000, options, tmp_path, "", "")
    preview = render("Configure Python", selected, "md")
    assert "Open questions" in preview
    assert "Technical decisions" not in preview


def test_replaces_versionless_technologies_and_preserves_goal(tmp_path):
    messages, *_ = parse(
        "User: Build a reporting tool using MySQL.\n"
        "Assistant: We could introduce Kafka for events.\n"
        "User: Pass on Kafka. Replace MySQL with SQLite.",
        "text",
    )
    options = Options()
    messages, records = prepare(messages, options)
    selected, resolved, *_ = generate("Continue building reports", messages, records, 1000, options, tmp_path, "", "")
    preview = render("Continue building reports", selected, "md")
    assert "Build a reporting tool" in preview
    assert "SQLite" in preview
    assert "MySQL" not in preview
    assert any("Kafka" in item.statement and item.status == "rejected" for item in resolved)
    assert all("Kafka" not in item.statement or item.status != "proposed" for item in resolved)


def test_provider_failure_is_reported_without_leaking_credentials(monkeypatch):
    import httpx
    from app import extract

    secret = "local-provider-key-fixture"
    monkeypatch.setenv("RELAY_GROQ_KEY", secret)
    monkeypatch.setenv("RELAY_GROQ_MODEL", "fixture-model")

    def fail(*args, **kwargs):
        request = httpx.Request("POST", "https://example.invalid", headers={"Authorization": "Bearer " + secret})
        response = httpx.Response(401, request=request, text=secret)
        response.raise_for_status()

    monkeypatch.setattr(extract, "complete", fail)
    with TestClient(app) as client:
        key = client.post("/api/v1/conversations/import", json={"text": TRANSCRIPT}).json()["id"]
        response = client.post("/api/v1/context/generate", json={
            "task": "Continue implementing the application", "conversation_id": key,
            "options": {"provider": "groq", "external_consent": True},
        })
    assert response.status_code == 201
    assert secret not in response.text
    result = response.json()
    assert_context(result)
    diagnostics = result["diagnostics"]
    assert diagnostics["requested_provider"] == diagnostics["attempted_provider"] == "groq"
    assert diagnostics["executed_provider"] == "offline"
    assert diagnostics["executed_model"] is None
    assert diagnostics["fallback_occurred"] and "HTTP 401" in diagnostics["fallback_reason"]


def test_later_user_instruction_can_restore_a_rejected_choice(tmp_path):
    messages, *_ = parse("User: Do not use RabbitMQ.\nUser: Go with RabbitMQ.", "text")
    options = Options()
    messages, records = prepare(messages, options)
    selected, resolved, *_ = generate("Configure messaging", messages, records, 1000, options, tmp_path, "", "")
    assert [record.status for record in resolved] == ["superseded", "confirmed"]
    preview = render("Configure messaging", selected, "md")
    assert "Go with RabbitMQ" in preview
    assert "Do not use RabbitMQ" not in preview


def test_reuses_successful_groq_extraction_across_budgets(monkeypatch):
    from app import extract

    monkeypatch.setenv("RELAY_GROQ_KEY", "fixture")
    monkeypatch.setenv("RELAY_GROQ_MODEL", "fixture-model")
    calls = []

    def provider(*args, **kwargs):
        calls.append(1)
        kwargs["diagnostics"]["request_count"] += 1
        return '{"records":[]}'

    monkeypatch.setattr(extract, "complete", provider)
    with TestClient(app) as client:
        key = client.post("/api/v1/conversations/import", json={"text": TRANSCRIPT}).json()["id"]
        request = {"conversation_id": key, "task": "Continue project work",
                   "options": {"provider": "groq", "external_consent": True}}
        first = client.post("/api/v1/context/generate", json={**request, "budget": 1000}).json()["diagnostics"]
        second = client.post("/api/v1/context/generate", json={**request, "budget": 2000}).json()["diagnostics"]
    assert len(calls) == 1 and first["request_count"] == 1
    assert second["cache_hit"] and second["request_count"] == 0 and second["executed_provider"] == "groq"


@pytest.mark.parametrize("instruction", [
    "Never require a working network connection.",
    "Never replace identifiers with aliases.",
    "Never use sample records containing personal data.",
])
def test_prohibitions_are_confirmed_constraints(instruction):
    messages, *_ = parse("User: " + instruction, "text")
    record, = build_records(messages, "offline", "")
    assert (record.category, record.status, record.mandatory) == ("constraint", "confirmed", True)


def test_rank_and_budget_preserve_late_authoritative_facts(tmp_path):
    transcript = (
        "User: Never log account IDs.\nAssistant: Let's draft the migration notes.\n"
        + "\n".join(f"User: During migration review the operator asked about draft note {i}." for i in range(30))
        + "\nUser: Use Python 3.12. The retry path is implemented. "
          "Uploads still fail with ERR_STREAM_CLOSED. The previous incident was fixed using retry_manifest.json."
    )
    messages, *_ = parse(transcript, "text")
    options = Options()
    safe, records = prepare(messages, options)
    selected, _, _, _, _ = generate("Continue migration", safe, records, 500, options, tmp_path, "", "")
    output = render("Continue migration", selected, "md")
    assert all(fact in output for fact in ("Never log account IDs", "Python 3.12", "retry path is implemented",
                                           "ERR_STREAM_CLOSED", "retry_manifest.json"))
    assert max(export_counts("Continue migration", selected).values()) <= 500


def test_synthesis_rejects_unknown_references_and_preserves_controls(monkeypatch):
    from app.context import priority
    from app.synthesis import synthesize_order

    monkeypatch.setenv("RELAY_GROQ_KEY", "fixture-key")
    messages, *_ = parse("User: Never publish customer names.\nUser: Use Python 3.12.\n"
                         "User: Require OAuth.\nUser: I prefer plain logs.\nUser: The project goal is a simpler workflow.", "text")
    records = build_records(messages, "offline", "")
    monkeypatch.setattr("app.synthesis.complete", lambda *args, **kwargs: '{"ordered_ids":["fake"]}')
    unchanged, report = synthesize_order("Improve workflow", records, "groq", "fixture", priority)
    assert unchanged == records and not report["applied"]
    monkeypatch.setattr("app.synthesis.complete", lambda *args, **kwargs: '{"ordered_ids":["r5","r4"]}')
    ordered, report = synthesize_order("Improve workflow", records, "groq", "fixture", priority)
    assert report["applied"]
    assert [record.id for record in ordered if priority(record) <= 1] == ["r1", "r3", "r2"]
    assert {record.id: record.statement for record in ordered} == {record.id: record.statement for record in records}
