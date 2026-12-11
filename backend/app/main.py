import asyncio
import json
import os
import shutil
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if not os.getenv("RELAY_MODE") and not os.getenv("RELAY_PROFILE"):
    load_dotenv(ROOT / ".env")

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .context import Options, export_counts, generate, prepare, render, resolve
from .demo import REPORTS, Demo, DeploymentBoundary, browser_enabled, enabled, sweep_periodically
from .extract import Record, provider_settings, redact, verify
from .hosted import MAX_TRANSCRIPT_BYTES, hosted, onnx_enabled, proxy_configured
from .ingest import Message, parse
from .shared_import import ShareError, fetch_share, share_id
from .storage import DATA, Base, Conversation, Evaluation, Package, SharedImport, engine, session
from .tokens import count

API = "/api/v1"
LOCK = RLock()
EMBEDDING = os.getenv("RELAY_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
RERANKER = os.getenv("RELAY_RERANK_MODEL", "")


def seed_demo(engine):
    fixtures = [
        ("Atlas release dashboard", (ROOT / "datasets/samples/conversation.md").read_text()),
        ("Trailhead reservation API", """User: Build a reservation API for a fictional park.
Assistant: PostgreSQL can enforce one reservation per time slot.
User: Use PostgreSQL. Keep all reservation times in UTC and never collect payment details.
User: Creating reservations is implemented. Duplicate requests currently return HTTP 500.
Assistant: Investigate the unique constraint and map duplicate reservations to HTTP 409."""),
    ]
    with Session(engine) as db:
        for title, text in fixtures:
            messages, branches, documents = parse(text, "text", 0, None)
            data = conversation_data(messages, title, False, True, branches, documents)
            db.add(Conversation(id=data["id"], data=data))
        db.commit()


@asynccontextmanager
async def startup(app):
    if hosted() and not proxy_configured():
        raise RuntimeError("Set the hosted proxy shared key before starting Render.")
    if deployed:
        origin = urlsplit(os.getenv("RELAY_WEB_ORIGIN", ""))
        if origin.scheme != "https" or not origin.hostname or origin.username or origin.path or origin.query or origin.fragment:
            raise RuntimeError("Set RELAY_WEB_ORIGIN to the exact HTTPS workspace origin.")
    if enabled():
        app.state.demo = Demo(DATA / "sessions")
        app.state.demo.sweep()
        sweeper = asyncio.create_task(sweep_periodically(app.state.demo))
        try:
            yield
        finally:
            sweeper.cancel()
            with suppress(asyncio.CancelledError):
                await sweeper
    else:
        Base.metadata.create_all(engine)
        yield


deployed = enabled() or os.getenv("RELAY_MODE") == "private"
app = FastAPI(title="ContextRelay", version="1.0.0", lifespan=startup, redirect_slashes=not deployed,
              docs_url=None if deployed else "/docs", redoc_url=None if deployed else "/redoc",
              openapi_url=None if deployed else "/openapi.json")
if not deployed:
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-Relay-Request"])
app.add_middleware(DeploymentBoundary, seed=seed_demo)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    if enabled() or deployed:
        details = [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]
        return JSONResponse({"detail": details}, status_code=422)
    return await request_validation_exception_handler(request, error)


class ImportRequest(BaseModel):
    title: str = Field("Imported conversation", min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=2_000_000)
    kind: Literal["text", "json"] = "text"
    document: int = Field(0, ge=0)
    branch: str | None = None
    preview: bool = False
    redact: bool = True


class LinkImportRequest(BaseModel):
    url: str = Field(min_length=1, max_length=256)
    preview: bool = True
    redact: bool = True
    preview_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class GenerateRequest(BaseModel):
    conversation_id: str
    task: str = Field(min_length=3, max_length=4000)
    budget: int = Field(2000, ge=64, le=64000)
    options: Options = Field(default_factory=Options)


class EditRequest(BaseModel):
    record_id: str
    statement: str | None = Field(default=None, min_length=1, max_length=16000)
    exclude: bool | None = None


def now():
    return datetime.now(timezone.utc).isoformat()


def found(db, model, key):
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, "Item not found")
    return row


def message_models(data):
    return [Message.model_validate(message) for message in data["messages"]]


def package_records(data):
    return [Record.model_validate(record) for record in data["records"] if record["id"] not in data["excluded"]]


def conversation_summary(data):
    return {key: value for key, value in data.items() if key != "messages" and key != "record_cache"}


def package_summary(data):
    return {key: data[key] for key in ("id", "task", "conversation_id", "created", "metrics")}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get(API + "/settings")
def settings():
    neural = onnx_enabled()
    embedding = EMBEDDING if not hosted() else "MiniLM-L6-v2 (quantized ONNX)" if neural else None
    return {
        "demo": enabled(), "browser_import": browser_enabled(), "ephemeral_host": hosted(),
        "neural_retrieval": not hosted() or neural,
        "embedding_model": embedding, "rerank_model": RERANKER if not enabled() and RERANKER else None,
        "providers": {name: {"key_configured": bool(key) and (not enabled() or name == "groq"),
                             "model": model if not enabled() or name == "groq" else ""}
                      for name in ("gemini", "groq") for key, model in [provider_settings(name)]},
        "tokenizer": "cl100k_base (estimate for other tokenizers)",
        "defaults": {"budget": 2000, **Options().model_dump()},
    }


@app.get(API + "/sample")
def sample():
    return {"title": "Atlas release dashboard", "text": (ROOT / "datasets/samples/conversation.md").read_text()}


@app.post(API + "/conversations/import")
def import_conversation(request: ImportRequest, db: Session = Depends(session)):
    if hosted() and len(request.text.encode()) > MAX_TRANSCRIPT_BYTES:
        raise HTTPException(413, "The hosted demo accepts up to 24,000 UTF-8 bytes per conversation.")
    if enabled() and len(request.text) > 60_000:
        raise HTTPException(413, "Demo conversations are limited to 60,000 characters.")
    try:
        messages, branches, documents = parse(request.text, request.kind, request.document, request.branch)
    except (ValueError, TypeError, RecursionError) as error:
        raise HTTPException(422, "Invalid conversation structure" if isinstance(error, ValidationError) else str(error)) from None
    check_demo_messages(messages)
    data = conversation_data(messages, request.title, request.preview, request.redact, branches, documents)
    if not request.preview:
        db.add(Conversation(id=data["id"], data=data))
        db.commit()
    return data


def check_demo_messages(messages):
    if hosted() and sum(len(message.content.encode()) for message in messages) > MAX_TRANSCRIPT_BYTES:
        raise HTTPException(413, "The hosted demo accepts up to 24,000 UTF-8 bytes per conversation.")
    if enabled() and (len(messages) > 150 or sum(len(message.content) for message in messages) > 60_000):
        raise HTTPException(413, "Demo conversations are limited to 150 messages and 60,000 characters.")


def redact_metadata(value):
    if isinstance(value, dict):
        return {key: redact_metadata(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_metadata(item) for item in value]
    return redact(value) if isinstance(value, str) else value


def conversation_data(messages, title, preview, redaction, branches, documents):
    key = None if preview else str(uuid4())
    values = [
        {**message.model_dump(), "conversation_id": key,
         "content": redact(message.content) if redaction else message.content,
         "metadata": redact_metadata(message.metadata) if redaction else message.metadata}
        for message in messages
    ]
    return {"id": key, "title": redact(title) if redaction else title, "created": now(),
            "messages": values, "message_count": len(messages),
            "original_tokens": count("\n".join(message.content for message in messages)),
            "branches": branches, "documents": documents, "redacted": redaction, "indexed": False}


def existing_share(db, key, fingerprint=None):
    predicate = SharedImport.share_id == key
    if fingerprint is not None:
        predicate = or_(predicate, SharedImport.fingerprint == fingerprint)
    existing = db.scalar(select(SharedImport).where(predicate).limit(1))
    if existing is not None:
        raise HTTPException(409, "This shared conversation has already been imported.")


@app.post(API + "/conversations/import-link")
def import_link(request: LinkImportRequest, db: Session = Depends(session)):
    try:
        key = share_id(request.url)
        existing_share(db, key)
        db.rollback()  # Do not hold a database transaction open across the network request.
        title, messages, diagnostics = fetch_share(key)
    except ShareError as error:
        detail = {"message": str(error), "diagnostics": error.diagnostics} if hasattr(error, "diagnostics") else str(error)
        raise HTTPException(error.status, detail) from None

    check_demo_messages(messages)
    transcript = [(message.role, message.content) for message in messages]
    fingerprint = sha256(json.dumps(transcript, ensure_ascii=False).encode()).hexdigest()
    digest = sha256(json.dumps([key, title, [message.model_dump() for message in messages], request.redact],
                               ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if not request.preview and request.preview_digest != digest:
        raise HTTPException(409, "The share or redaction setting changed. Fetch the conversation again before importing.")
    data = {**conversation_data(messages, title, request.preview, request.redact, [], []),
            "import_diagnostics": diagnostics}
    with LOCK:
        existing_share(db, key, fingerprint)
        if not request.preview:
            try:
                db.add(Conversation(id=data["id"], data=data))
                db.flush()
                db.add(SharedImport(share_id=key, fingerprint=fingerprint, conversation_id=data["id"]))
                db.commit()
            except IntegrityError:
                db.rollback()
                raise HTTPException(409, "This shared conversation has already been imported.") from None
    return {**data, "preview_digest": digest} if request.preview else data


@app.get(API + "/conversations")
def conversations(db: Session = Depends(session)):
    return sorted((conversation_summary(row.data) for row in db.scalars(select(Conversation))), key=lambda item: item["created"], reverse=True)


@app.get(API + "/conversations/{key}")
def conversation(key: str, db: Session = Depends(session)):
    data = found(db, Conversation, key).data
    return {**conversation_summary(data), "messages": data["messages"]}


@app.delete(API + "/conversations/{key}", status_code=204)
def delete_conversation(key: str, db: Session = Depends(session)):
    with LOCK:
        db.delete(found(db, Conversation, key))
        db.commit()
        directory = db.info["directory"] / "indexes" / key
        if directory.exists():
            shutil.rmtree(directory)
    return Response(status_code=204)


def get_records(row, options, db):
    data = row.data
    _, model = provider_settings(options.provider, options.model)
    cache_key = json.dumps(["extraction-v5", options.provider, model, options.redact])
    cache = data.get("record_cache", {})
    messages = message_models(data)
    diagnostics = {
        "requested_provider": options.provider, "executed_provider": "offline",
        "executed_model": None, "attempted_provider": None, "attempted_model": None,
        "fallback_occurred": False, "fallback_reason": None, "llm_latency_ms": 0.0,
        "token_usage": {}, "retrieval_strategy": options.strategy,
        "embedding_backend": f"sentence-transformers/FAISS ({EMBEDDING})" if options.strategy != "bm25" else None,
        "cache_hit": cache_key in cache, "request_count": 0,
    }
    if diagnostics["cache_hit"]:
        if options.redact:
            messages = [message.model_copy(update={"content": redact(message.content)}) for message in messages]
        diagnostics["token_usage"] = None
        entry = cache[cache_key]
        diagnostics.update(executed_provider=options.provider, executed_model=entry["model"])
        return messages, [Record.model_validate(value) for value in entry["records"]], diagnostics
    demo = db.info.get("demo")
    if demo is not None and options.provider == "groq":
        deadline = perf_counter() + (25 if hosted() else 50)
        diagnostics.update(_reserve_request=demo.reserve_provider, _output_limit=1024, _deadline=deadline)
    try:
        messages, records = prepare(messages, options, diagnostics)
    finally:
        for field in ("_reserve_request", "_output_limit", "_deadline"):
            diagnostics.pop(field, None)
    if not diagnostics["fallback_occurred"]:
        cache = {**cache, cache_key: {"model": diagnostics["executed_model"],
                                      "records": [record.model_dump() for record in records]}}
    row.data = {**data, "indexed": True, "record_cache": cache}
    db.commit()
    return messages, records, diagnostics


def run_pipeline(row, task, budget, options, db):
    if enabled():
        if options.synthesis or options.provider == "gemini" or options.strategy == "rerank":
            raise HTTPException(403, "This setting is available in the private workspace.")
        if budget > 8000 or options.top_k > 24:
            raise HTTPException(422, "The demo supports up to 8,000 output tokens and retrieval depth 24.")
        options = options.model_copy(update={"model": ""})
    if hosted() and options.chunking == "sliding" and options.overlap > options.chunk_size // 2:
        raise HTTPException(422, "The hosted demo limits sliding overlap to half the chunk size.")
    if options.strategy == "rerank" and not RERANKER:
        raise HTTPException(422, "Set RELAY_RERANK_MODEL before using reranking")
    try:
        messages, records, diagnostics = get_records(row, options, db)
        requested = options.strategy
        directory = db.info["directory"] / "indexes" / row.id
        embedding = "onnx-minilm-l6-v2" if onnx_enabled() else EMBEDDING
        if hosted() and not onnx_enabled() and requested != "bm25":
            options = options.model_copy(update={"strategy": "bm25"})
            diagnostics.update(retrieval_fallback_reason="Neural retrieval is disabled on this host.")
        try:
            result = generate(task, messages, records, budget, options, directory, embedding, RERANKER, diagnostics)
        except (ImportError, OSError, RuntimeError):
            if not hosted() or options.strategy == "bm25":
                raise
            # An unavailable native runtime or model must not disable the demo.
            options = options.model_copy(update={"strategy": "bm25"})
            diagnostics.update(retrieval_fallback_reason="The hosted neural runtime was unavailable.")
            result = generate(task, messages, records, budget, options, directory, embedding, RERANKER, diagnostics)
        diagnostics.update(requested_retrieval_strategy=requested, retrieval_strategy=options.strategy)
        if options.strategy == "bm25":
            diagnostics["embedding_backend"] = None
        elif onnx_enabled():
            diagnostics["embedding_backend"] = "ONNX Runtime/FAISS (quantized MiniLM-L6-v2)"
        return (*result, diagnostics)
    except (ImportError, OSError):
        raise HTTPException(503, "Neural model unavailable. Install requirements-neural.txt and cache the configured model, or select BM25.") from None
    except (ValueError, RuntimeError) as error:
        if str(error).startswith(("Configure", "gemini extraction", "groq extraction")):
            raise HTTPException(503, str(error)) from None
        raise HTTPException(503, "Context processing failed. Check the configured model and dependencies.") from None


@app.post(API + "/conversations/{key}/index")
def index_conversation(key: str, options: Options, db: Session = Depends(session)):
    with LOCK:
        row = found(db, Conversation, key)
        _, records, _, matches, _, diagnostics = run_pipeline(row, "project context", 2000, options.model_copy(update={"synthesis": False}), db)
    return {"records": records, "retrieved_chunks": len(matches), "strategy": diagnostics["retrieval_strategy"], "diagnostics": diagnostics}


@app.get(API + "/conversations/{key}/records")
def records(key: str, db: Session = Depends(session)):
    with LOCK:
        messages, values, _ = get_records(found(db, Conversation, key), Options(), db)
    return resolve(values, messages=messages)


@app.post(API + "/context/generate", status_code=201)
def create_context(request: GenerateRequest, db: Session = Depends(session)):
    started = perf_counter()
    if enabled():
        request.options = request.options.model_copy(update={"model": ""})
    task = redact(request.task.strip()) if request.options.redact else request.task.strip()
    if len(task) < 3:
        raise HTTPException(422, "Enter a next task with at least three characters")
    with LOCK:
        row = found(db, Conversation, request.conversation_id)
        selected, records, warnings, matches, scores, diagnostics = run_pipeline(row, task, request.budget, request.options, db)
        key = str(uuid4())
        original = row.data["original_tokens"]
        value = {"id": key, "conversation_id": row.id, "task": task, "budget": request.budget, "created": now(),
                 "options": request.options.model_dump(exclude={"external_consent"}), "warnings": warnings,
                 "records": [record.model_dump() for record in records], "excluded": [], "selected": [record.id for record in selected],
                 "selected_records": [record.model_dump() for record in selected], "matches": matches, "scores": scores, "diagnostics": diagnostics,
                 "metrics": {"original_tokens": original, "latency_ms": round((perf_counter() - started) * 1000, 2),
                             "strategy": diagnostics["retrieval_strategy"], "provider": diagnostics["executed_provider"]}}
        refresh(value)
        db.add(Package(id=key, conversation_id=row.id, data=value))
        db.commit()
    return value


def selected_for(data):
    return [Record.model_validate(value) for value in data["selected_records"] if value["id"] not in data["excluded"]]


def refresh(data):
    selected = selected_for(data)
    detailed = data["options"].get("detailed_provenance", True)
    counts = export_counts(data["task"], selected, detailed)
    original = data["metrics"]["original_tokens"]
    data["preview"] = render(data["task"], selected, "md", detailed)
    data["metrics"].update({"tokens": counts["md"], "format_tokens": counts, "tokens_saved": original - counts["md"],
                            "compression": round(100 * (1 - counts["md"] / max(1, original)), 2),
                            "budget_ok": max(counts.values()) <= data["budget"]})


@app.get(API + "/context")
def list_context(db: Session = Depends(session)):
    return sorted((package_summary(row.data) for row in db.scalars(select(Package))), key=lambda item: item["created"], reverse=True)


@app.get(API + "/context/{key}")
def read_context(key: str, db: Session = Depends(session)):
    return found(db, Package, key).data


@app.patch(API + "/context/{key}")
def edit_context(key: str, request: EditRequest, db: Session = Depends(session)):
    with LOCK:
        row = found(db, Package, key)
        data = json.loads(json.dumps(row.data))
        target = next((value for value in data["records"] if value["id"] == request.record_id), None)
        if target is None:
            raise HTTPException(404, "Record not found")
        if request.statement is not None:
            conversation = found(db, Conversation, row.conversation_id)
            source = {message.id: message for message in message_models(conversation.data)}
            if data["options"]["redact"]:
                source = {key: message.model_copy(update={"content": redact(message.content)}) for key, message in source.items()}
            target["statement"] = redact(request.statement) if data["options"]["redact"] else request.statement
            target["verification"] = verify(Record.model_validate(target), source)
            if target["verification"] in {"unsupported", "contradicted"}:
                target["status"] = "unverified"
                request.exclude = True
            for i, value in enumerate(data["selected_records"]):
                if value["id"] == request.record_id:
                    data["selected_records"][i] = target.copy()
        excluded = set(data["excluded"])
        if request.exclude is True:
            excluded.add(request.record_id)
        elif request.exclude is False:
            if target["verification"] in {"unsupported", "contradicted"}:
                raise HTTPException(422, "Restore a supported statement before including this record")
            excluded.discard(request.record_id)
        data["excluded"] = sorted(excluded)
        refresh(data)
        row.data = data
        db.commit()
    return data


@app.get(API + "/context/{key}/sources")
def sources(key: str, db: Session = Depends(session)):
    row = found(db, Package, key)
    messages = message_models(found(db, Conversation, row.conversation_id).data)
    if row.data["options"]["redact"]:
        messages = [message.model_copy(update={"content": redact(message.content)}) for message in messages]
    return messages


@app.get(API + "/context/{key}/export")
def export(key: str, format: Literal["md", "json", "txt"] = "md", db: Session = Depends(session)):
    data = found(db, Package, key).data
    records = selected_for(data)
    text = render(data["task"], records, format, data["options"].get("detailed_provenance", True))
    if count(text) > data["budget"]:
        raise HTTPException(409, "This export exceeds the token budget")
    mime = {"md": "text/markdown", "json": "application/json", "txt": "text/plain"}
    return Response(text, media_type=mime[format], headers={"Content-Disposition": f"attachment; filename=contextrelay.{format}"})


class EvaluationRequest(BaseModel):
    budget: int = Field(1000, ge=128, le=8000)
    split: Literal["evaluation", "development", "long-evaluation", "long-development"] = "evaluation"
    provider: Literal["offline", "gemini", "groq"] = "offline"
    strategy: Literal["bm25", "vector", "hybrid"] = "bm25"
    model: str = Field("", max_length=160)
    external_consent: bool = False


@app.post(API + "/evaluation/run", status_code=201)
def evaluate(request: EvaluationRequest, db: Session = Depends(session)):
    if enabled():
        raise HTTPException(403, "Benchmark execution requires the private workspace.")
    from .evaluation import run_evaluation
    from .long_evaluation import BUDGETS, run_long

    if request.provider != "offline" and not request.external_consent:
        raise HTTPException(422, "Approve external processing before running a live benchmark")
    try:
        if request.split.startswith("long-"):
            result = run_long(request.split, request.provider, request.model, EMBEDDING, BUDGETS,
                              DATA / "benchmark" / "checkpoint.sqlite3",
                              requests=12, tokens=24_000, keep_output=True)
        else:
            result = run_evaluation(request.budget, request.split, request.provider, request.model, request.strategy, EMBEDDING)
    except (RuntimeError, ValueError, ImportError, OSError, KeyError, TypeError, httpx.HTTPError) as error:
        if str(error) == "This benchmark checkpoint is already in use.":
            raise HTTPException(409, str(error)) from None
        raise HTTPException(503, "Evaluation failed. Check the model, dependencies, and provider configuration.") from None
    key = str(uuid4())
    data = {"id": key, **result}
    db.add(Evaluation(id=key, data=data))
    db.commit()
    return data


@app.get(API + "/evaluation/{key}")
def get_evaluation(key: str, db: Session = Depends(session)):
    return evaluation_data(db, key)


def evaluation_data(db, key):
    if key in REPORTS:
        report = ROOT / "datasets/reports" / (key + ".json")
        if report.exists():
            return {"id": key, **json.loads(report.read_text())}
    if enabled():
        raise HTTPException(404, "Report not found")
    return found(db, Evaluation, key).data


@app.get(API + "/evaluation/{key}/export")
def export_evaluation(key: str, format: Literal["json", "csv"] = "json", db: Session = Depends(session)):
    from .evaluation import as_csv

    data = evaluation_data(db, key)
    content = json.dumps(data, ensure_ascii=False, indent=2) if format == "json" else as_csv(data)
    return Response(content, media_type="application/json" if format == "json" else "text/csv",
                    headers={"Content-Disposition": f"attachment; filename=contextrelay-evaluation.{format}"})
