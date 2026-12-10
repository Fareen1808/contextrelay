"""Durable checkpoints for synthetic benchmarks, separated by run signature."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager

from .extract import QuotaStop
from .tokens import count


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@contextmanager
def checkpoint_lease(path):
    """Prevent concurrent executions from repeating chargeable calls on the same checkpoint."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(path.with_suffix(".lease.sqlite3"), timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise RuntimeError("This benchmark checkpoint is already in use.") from None
        try:
            yield
        finally:
            lock.rollback()


class EvaluationStore:
    def __init__(self, path, signature):
        self.path = path
        self.namespace = digest(signature)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS checkpoint (id TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def get(self, kind, key):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT value FROM checkpoint WHERE id = ?", (self.key(kind, key),)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, kind, key, value):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES (?, ?)", (self.key(kind, key), json.dumps(value)))

    def key(self, kind, key):
        # Prompt-keyed extraction and completion caches can serve different benchmark grids.
        namespace = "" if kind in {"extract", "complete"} else self.namespace
        return digest([kind, namespace, key])


class Consumption:
    def __init__(self, requests, tokens, store):
        self.request_limit = requests
        self.token_limit = tokens
        self.requests = 0
        self.estimated_input_tokens = 0
        self.budgeted_tokens = 0
        self.last_reservation = (0, 0)
        self.reported = {}
        self.store = store
        saved = store.get("usage", "total") or {}
        self.cumulative = {"requests": saved.get("requests", 0),
                           "estimated_input_tokens": saved.get("estimated_input_tokens", 0),
                           "reported_tokens": saved.get("reported_tokens") or {}}

    def persist(self):
        self.store.put("usage", "total", self.cumulative)

    def reserve(self, body):
        estimate = count(json.dumps(body, ensure_ascii=False))
        output_reserve = body.get("max_completion_tokens", 2048)
        if self.requests >= self.request_limit or self.budgeted_tokens + estimate + output_reserve > self.token_limit:
            raise QuotaStop("Configured live request or token budget reached.")
        self.requests += 1
        self.last_reservation = (estimate, output_reserve)
        self.budgeted_tokens += estimate + output_reserve
        self.estimated_input_tokens += estimate
        self.cumulative["requests"] += 1
        self.cumulative["estimated_input_tokens"] += estimate
        self.persist()

    def usage(self, usage, fields):
        used = usage.get(fields["total_tokens"])
        if type(used) is int and used >= 0:
            estimate, reserved = self.last_reservation
            self.budgeted_tokens += max(estimate, used) - (estimate + reserved)
        for key, field in fields.items():
            amount = usage.get(field)
            if type(amount) is int and amount >= 0:
                self.reported[key] = self.reported.get(key, 0) + amount
                total = self.cumulative["reported_tokens"]
                total[key] = total.get(key, 0) + amount
        self.persist()

    def report(self):
        return {"requests": self.requests, "estimated_input_tokens": self.estimated_input_tokens,
                "reported_tokens": dict(self.reported) or None, "budgeted_tokens": self.budgeted_tokens}

    def diagnostics(self, store):
        return {"token_usage": {}, "llm_latency_ms": 0.0, "_batch_cache": store, "_output_limit": 2048,
                "_reserve_request": self.reserve, "_record_usage": self.usage}
