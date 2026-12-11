"""Synthetic stress test against the limited Docker container (standard library only)."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ORIGIN = "https://demo.vercel.app"
BACKEND = os.getenv("RELAY_SMOKE_URL", "http://127.0.0.1:19080")
KEY = os.environ["RELAY_SMOKE_KEY"]
STRATEGY = os.getenv("RELAY_SMOKE_STRATEGY", "bm25")
COOKIE = ""


def api(path, payload=None, method=None, allowed=200):
    global COOKIE
    headers = {"x-relay-proxy-key": KEY, "x-relay-client-ip": "192.0.2.8",
               "Origin": ORIGIN, "x-relay-request": "1"}
    if COOKIE:
        headers["Cookie"] = COOKIE
    if payload is not None:
        headers["Content-Type"] = "application/json"
    request = Request(BACKEND + "/api/v1" + path, None if payload is None else json.dumps(payload).encode(),
                      headers=headers, method=method)
    try:
        response = urlopen(request, timeout=180)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == allowed, (path, response.status, response.read(200))
        if cookie := response.headers.get("Set-Cookie"):
            COOKIE = cookie.split(";", 1)[0]
        data = response.read()
        return json.loads(data) if "application/json" in response.headers.get("Content-Type", "") else data


deadline = monotonic() + 90
while True:
    try:
        with urlopen(BACKEND + "/health", timeout=2) as health:
            assert json.load(health)["status"] == "ok"
        break
    except (OSError, URLError):
        if monotonic() > deadline:
            raise
        sleep(1)

try:
    urlopen(BACKEND + "/api/v1/conversations")
except HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("Direct access unexpectedly succeeded")

api("/session", method="POST")
assert api("/settings")["neural_retrieval"] == (STRATEGY == "hybrid")
assert len(api("/conversations")) == 2
assert api("/evaluation/run", {}, allowed=403)
assert api("/evaluation/long-quality-offline")["rows"]

turn = "User: Use UTC for queue retries. Keep the API contract unchanged. "
turn += "".join(f"Component {i} returned HTTP 403 during TLS authorization. " for i in range(400))
text = turn + "\nAssistant: Propose investigating the request filter chain."
assert 22_000 < len(text.encode()) < 24_000
row = api("/conversations/import", {"text": text})
request = {"conversation_id": row["id"], "task": "Investigate HTTP 403 in the TLS request filter chain.",
           "budget": 8000, "options": {"strategy": STRATEGY, "chunking": "sliding", "chunk_size": 128,
                                        "overlap": 64, "top_k": 24}}
started = monotonic()
for attempt in range(2):
    with ThreadPoolExecutor(max_workers=7) as parallel:
        generation = parallel.submit(api, "/context/generate", request, allowed=201)
        reads = [parallel.submit(api, "/conversations") for _ in range(6)]
        package = generation.result()
        assert all(len(read.result()) == 3 for read in reads)
    diagnostics = package["diagnostics"]
    assert package["metrics"]["strategy"] == STRATEGY, diagnostics
    assert diagnostics["cache_hit"] == bool(attempt)
    assert bool(diagnostics["embedding_backend"]) == (STRATEGY == "hybrid")
    assert package["metrics"]["budget_ok"]
    assert b"HTTP 403" in api(f"/context/{package['id']}/export")
print(f"{STRATEGY} cold+cached generation: {monotonic() - started:.2f}s")

request["options"].update(provider="groq", external_consent=True)
diagnostics = api("/context/generate", request, allowed=201)["diagnostics"]
assert diagnostics["fallback_occurred"] and diagnostics["request_count"] == 0
assert "quota" in diagnostics["fallback_reason"]
first = row["id"]
COOKIE = ""
api("/session", method="POST")
assert api(f"/conversations/{first}", allowed=404)
print("Direct access blocked; sessions, evaluation controls, cache, export, and Groq quota fallback verified.")
