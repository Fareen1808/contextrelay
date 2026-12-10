import json

import httpx

from app import extract, long_evaluation


def test_retry_after_and_request_accounting(monkeypatch):
    calls, waits = [], []
    request = httpx.Request("POST", "https://example.invalid")
    responses = iter([
        httpx.Response(429, headers={"Retry-After": "4"}, request=request),
        httpx.Response(200, json={"ok": True}, request=request),
        httpx.Response(429, headers={"Retry-After": "90"}, request=request),
    ])
    monkeypatch.setattr(extract.httpx, "post", lambda *args, **kwargs: next(responses))
    monkeypatch.setattr(extract, "sleep", waits.append)
    diagnostics = {"_reserve_request": calls.append}
    assert extract.provider_post(str(request.url), {}, {"model": "test"}, diagnostics) == {"ok": True}
    assert waits == [4] and len(calls) == diagnostics["request_count"] == 2
    try:
        extract.provider_post(str(request.url), {}, {"model": "test"}, diagnostics)
    except httpx.HTTPStatusError as error:
        assert error.response.status_code == 429
    else:
        raise AssertionError("A long Retry-After must stop the request")
    assert waits == [4] and diagnostics["request_count"] == 3


def test_resumes_live_rows_without_repeating_completed_requests(tmp_path, monkeypatch):
    directory = tmp_path / "datasets/long-development"
    directory.mkdir(parents=True)
    case = {"id": "fixture", "task": "Check retention", "domain": "test", "transcript": "User: Keep the ledger.",
            "facts": [{"kind": "constraint", "value": "Keep the ledger", "question": "What must remain?", "source": "m1"}],
            "negatives": []}
    (directory / "cases.json").write_text(json.dumps([case]))
    monkeypatch.setattr(long_evaluation, "ROOT", tmp_path)
    monkeypatch.setenv("RELAY_GROQ_KEY", "fixture")
    calls = []

    def provider(name, model, instructions, data, json_mode, diagnostics):
        diagnostics["_reserve_request"]({"messages": [data], "max_completion_tokens": 10})
        calls.append(json_mode)
        return json.dumps({"answers": ["Keep the ledger."]}) if json_mode else "Keep the ledger."

    def stop(*args):
        raise extract.QuotaStop("Paused extraction.")

    monkeypatch.setattr(long_evaluation, "complete", provider)
    monkeypatch.setattr(long_evaluation, "build_records", stop)
    args = ("long-development", "groq", "fixture-model", "", (500,), tmp_path / "state.sqlite")
    first = long_evaluation.run_long(*args, requests=1)
    assert first["completed"] == 1 and first["failures"][0]["method"] == "Conventional summary"
    assert first["consumption"]["requests"] == 1
    second = long_evaluation.run_long(*args, requests=2)
    assert second["completed"] == 2 and second["failures"][0]["stage"] == "extraction"
    assert calls == [True, False, True]
    assert second["cumulative_consumption"]["requests"] == 3
    assert all(row["qa_accuracy"] == 1 for row in second["rows"])
