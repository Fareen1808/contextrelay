import json
import os
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Literal
from uuid import uuid4

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .context import Options, export_counts, generate, prepare, render, resolve
from .extract import Record, provider_settings, redact, verify
from .ingest import Message, parse
from .storage import DATA, Base, Conversation, Evaluation, Package, engine, session
from .tokens import count

API = "/api/v1"
LOCK = RLock()
EMBEDDING = os.getenv("RELAY_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
RERANKER = os.getenv("RELAY_RERANK_MODEL", "")


@asynccontextmanager
async def startup(_):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="ContextRelay", version="1.0.0", lifespan=startup)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])


class ImportRequest(BaseModel):
    title: str = Field("Imported conversation", min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=2_000_000)
    kind: Literal["text", "json"] = "text"
    document: int = Field(0, ge=0)
    branch: str | None = None
    preview: bool = False
    redact: bool = True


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
    return {
        "embedding_model": EMBEDDING, "rerank_model": RERANKER or None,
        "providers": {name: {"key_configured": bool(key), "model": model}
                      for name in ("gemini", "groq") for key, model in [provider_settings(name)]},
        "tokenizer": "cl100k_base (estimate for other tokenizers)",
        "defaults": {"budget": 2000, **Options().model_dump()},
    }


@app.get(API + "/sample")
def sample():
    return {"title": "Atlas release dashboard", "text": (ROOT / "datasets/samples/conversation.md").read_text()}


@app.post(API + "/conversations/import")
def import_conversation(request: ImportRequest, db: Session = Depends(session)):
    try:
        messages, branches, documents = parse(request.text, request.kind, request.document, request.branch)
    except (ValueError, TypeError, RecursionError) as error:
        raise HTTPException(422, "Invalid conversation structure" if isinstance(error, ValidationError) else str(error)) from None
    key = str(uuid4()) if not request.preview else None
    values = [
        {**message.model_dump(), "conversation_id": key,
         "content": redact(message.content) if request.redact else message.content}
        for message in messages
    ]
    data = {"id": key, "title": redact(request.title) if request.redact else request.title, "created": now(),
            "messages": values, "message_count": len(messages), "original_tokens": count("\n".join(m.content for m in messages)),
            "branches": branches, "documents": documents, "redacted": request.redact, "indexed": False}
    if not request.preview:
        db.add(Conversation(id=key, data=data))
        db.commit()
    return data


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
        directory = DATA / "indexes" / key
        if directory.exists():
            shutil.rmtree(directory)
    return Response(status_code=204)


def get_records(row, options, db):
    data = row.data
    cache_key = json.dumps([options.provider, options.model or provider_settings(options.provider)[1], options.redact])
    cache = data.get("record_cache", {})
    messages = message_models(data)
    if cache_key in cache:
        if options.redact:
            messages = [message.model_copy(update={"content": redact(message.content)}) for message in messages]
        return messages, [Record.model_validate(value) for value in cache[cache_key]]
    messages, records = prepare(messages, options)
    row.data = {**data, "indexed": True, "record_cache": {**cache, cache_key: [record.model_dump() for record in records]}}
    db.commit()
    return messages, records


def run_pipeline(row, task, budget, options, db):
    if options.strategy == "rerank" and not RERANKER:
        raise HTTPException(422, "Set RELAY_RERANK_MODEL before using reranking")
    try:
        messages, records = get_records(row, options, db)
        return generate(task, messages, records, budget, options, DATA / "indexes" / row.id, EMBEDDING, RERANKER)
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
        _, records, _, matches, _ = run_pipeline(row, "project context", 2000, options, db)
    return {"records": records, "retrieved_chunks": len(matches), "strategy": options.strategy}


@app.get(API + "/conversations/{key}/records")
def records(key: str, db: Session = Depends(session)):
    with LOCK:
        _, values = get_records(found(db, Conversation, key), Options(), db)
    return resolve(values)


@app.post(API + "/context/generate", status_code=201)
def create_context(request: GenerateRequest, db: Session = Depends(session)):
    started = perf_counter()
    task = redact(request.task.strip()) if request.options.redact else request.task.strip()
    if len(task) < 3:
        raise HTTPException(422, "Enter a next task with at least three characters")
    with LOCK:
        row = found(db, Conversation, request.conversation_id)
        selected, records, warnings, matches, scores = run_pipeline(row, task, request.budget, request.options, db)
        key = str(uuid4())
        original = row.data["original_tokens"]
        value = {"id": key, "conversation_id": row.id, "task": task, "budget": request.budget, "created": now(),
                 "options": request.options.model_dump(exclude={"external_consent"}), "warnings": warnings,
                 "records": [record.model_dump() for record in records], "excluded": [], "selected": [record.id for record in selected],
                 "selected_records": [record.model_dump() for record in selected], "matches": matches, "scores": scores,
                 "metrics": {"original_tokens": original, "latency_ms": round((perf_counter() - started) * 1000, 2),
                             "strategy": request.options.strategy, "provider": request.options.provider}}
        refresh(value)
        db.add(Package(id=key, conversation_id=row.id, data=value))
        db.commit()
    return value


def selected_for(data):
    return [Record.model_validate(value) for value in data["selected_records"] if value["id"] not in data["excluded"]]


def refresh(data):
    selected = selected_for(data)
    counts = export_counts(data["task"], selected)
    original = data["metrics"]["original_tokens"]
    data["preview"] = render(data["task"], selected, "md")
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
    text = render(data["task"], records, format)
    if count(text) > data["budget"]:
        raise HTTPException(409, "This export exceeds the token budget")
    mime = {"md": "text/markdown", "json": "application/json", "txt": "text/plain"}
    return Response(text, media_type=mime[format], headers={"Content-Disposition": f"attachment; filename=contextrelay.{format}"})


class EvaluationRequest(BaseModel):
    budget: int = Field(1000, ge=128, le=8000)
    split: Literal["evaluation", "development"] = "evaluation"
    provider: Literal["offline", "gemini", "groq"] = "offline"
    strategy: Literal["bm25", "vector", "hybrid"] = "bm25"
    model: str = Field("", max_length=160)
    external_consent: bool = False


@app.post(API + "/evaluation/run", status_code=201)
def evaluate(request: EvaluationRequest, db: Session = Depends(session)):
    from .evaluation import run_evaluation

    if request.provider != "offline" and not request.external_consent:
        raise HTTPException(422, "Approve external processing before running a live benchmark")
    try:
        result = run_evaluation(request.budget, request.split, request.provider, request.model, request.strategy, EMBEDDING)
    except (RuntimeError, ValueError, ImportError, OSError, KeyError, TypeError, httpx.HTTPError):
        raise HTTPException(503, "Evaluation failed. Check the model, dependencies, and provider configuration.") from None
    key = str(uuid4())
    data = {"id": key, **result}
    db.add(Evaluation(id=key, data=data))
    db.commit()
    return data


@app.get(API + "/evaluation/{key}")
def get_evaluation(key: str, db: Session = Depends(session)):
    return found(db, Evaluation, key).data


@app.get(API + "/evaluation/{key}/export")
def export_evaluation(key: str, format: Literal["json", "csv"] = "json", db: Session = Depends(session)):
    from .evaluation import as_csv

    data = found(db, Evaluation, key).data
    content = json.dumps(data, ensure_ascii=False, indent=2) if format == "json" else as_csv(data)
    return Response(content, media_type="application/json" if format == "json" else "text/csv",
                    headers={"Content-Disposition": f"attachment; filename=contextrelay-evaluation.{format}"})
