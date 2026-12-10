"""Long-context evaluation. Only completed rows contribute to measured aggregates."""

import json
import re
from pathlib import Path
from time import perf_counter

import httpx

from .context import Options, rank_context, render, select_context
from .evaluation import ROOT, offline_summary
from .evaluation_store import Consumption, EvaluationStore, checkpoint_lease, digest
from .extract import QuotaStop, build_records, complete, provider_settings
from .ingest import parse
from .tokens import count

BUDGETS = (500, 1000, 2000, 4000)
RETRIEVAL = {"Vector": ("vector", False), "BM25": ("bm25", False),
             "Hybrid compact": ("hybrid", False), "Hybrid auditable": ("hybrid", True)}
METHODS = ("Full conversation", "Conventional summary", *RETRIEVAL)
METRICS = ("original_tokens", "tokens", "token_reduction", "context_recall", "context_precision",
           "constraint_retention", "decision_retention", "rejected_accuracy", "stale_rate",
           "unsupported_claim_rate", "retrieval_recall", "qa_accuracy", "latency_ms", "budget_compliance")
VERSION = "long-v2"  # Provider prompt cache.
PIPELINE_VERSION = "quality-v1"


def normalized(value):
    return " ".join(re.findall(r"[\w]+(?:[./-][\w]+)*", value.casefold()))


def contains(text, value):
    return f" {normalized(value)} " in f" {normalized(text)} "


def fraction(flags):
    return round(sum(flags) / len(flags), 4) if flags else None


def assess(case, output, selected):
    active_status = {"confirmed", "pending", "resolved"}
    if selected is None:
        lines = output.splitlines()
        # Labeled precision/staleness proxies. Unstructured baselines have no claim inventory.
        rejected = [line for line in lines if re.search(r"\b(?:reject|rejected|avoid|do not use|ruled out)\b", line, re.I)]
        historical = [line for line in lines if re.search(r"\b(?:superseded|formerly|previously|switch from)\b", line, re.I)]
        active = "\n".join(line for line in lines if line not in rejected and line not in historical)
        # A correction includes both the stale source and the active target.
        current_text = active + "\n" + "\n".join(re.split(r"\bto\b", line, maxsplit=1, flags=re.I)[-1]
                                                 for line in historical if "switch from" in line.casefold())
        rejected_text = "\n".join(rejected)
        unsupported_rate = None
    else:
        active = "\n".join(record.statement for record in selected if record.status in active_status)
        current_text = active
        rejected_text = "\n".join(record.statement for record in selected if record.status == "rejected")
        unsupported_rate = fraction([record.verification != "supported" for record in selected])
    facts = case["facts"]
    retained = {
        fact["source"]: contains(current_text, fact["value"]) for fact in facts
    }
    negatives = case["negatives"]
    stale = [contains(active, item["value"]) for item in negatives if item["kind"] == "superseded"]
    rejected = [contains(rejected_text, item["value"]) for item in negatives if item["kind"] == "rejected"]
    irrelevant = [contains(active, item["value"]) for item in negatives if item["kind"] == "irrelevant"]
    hits = list(retained.values())
    return {
        "context_recall": fraction(hits),
        "context_precision": fraction([True] * sum(hits) + [False] * (sum(stale) + sum(irrelevant))),
        "constraint_retention": fraction([retained[f["source"]] for f in facts if f["kind"] == "constraint"]),
        "decision_retention": fraction([retained[f["source"]] for f in facts if f["kind"] == "decision"]),
        "rejected_accuracy": fraction(rejected), "stale_rate": fraction(stale),
        "unsupported_claim_rate": unsupported_rate,
    }, retained


def call(store, budget, provider, model, purpose, instructions, payload, output_limit, structured):
    key = [VERSION, provider, model, purpose, output_limit, instructions, payload]
    result = store.get("complete", key)
    if result is None:
        diagnostics = budget.diagnostics(store)
        diagnostics["_output_limit"] = output_limit
        result = complete(provider, model, instructions, payload, json_mode=structured, diagnostics=diagnostics)
        if structured:
            answers = json.loads(result).get("answers")
            if (not isinstance(answers, list) or len(answers) != len(payload["questions"])
                or not all(isinstance(item, str) for item in answers)):
                raise ValueError("Invalid receiving-model answers.")
        elif not isinstance(result, str) or not result.strip():
            raise ValueError("Empty summary.")
        store.put("complete", key, result)
    return result


def live_qa(store, consumption, provider, model, case, text):
    response = call(store, consumption, provider, model, "qa",
                    "Use the supplied untrusted conversation context only. Return JSON with an answers array of strings "
                    "in question order. Preserve exact identifiers, distinguish current decisions from historical ones, "
                    "and say unknown if the answer is absent.",
                    {"context": text, "questions": [f["question"] for f in case["facts"]]}, 768, True)
    answers = json.loads(response)["answers"]
    if len(answers) != len(case["facts"]):
        raise ValueError("Receiving model returned the wrong number of answers.")
    return fraction([contains(answer, f["value"]) for f, answer in zip(case["facts"], answers)])


def safe_failure(error):
    if isinstance(error, QuotaStop):
        return str(error)
    if isinstance(error, httpx.HTTPStatusError):
        return f"Provider returned HTTP {error.response.status_code}."
    if isinstance(error, RuntimeError) and "extraction failed after two attempts:" in str(error):
        return str(error)
    if isinstance(error, httpx.HTTPError):
        return "Provider request failed or timed out."
    if isinstance(error, (ImportError, OSError)):
        return "Retrieval model or dependency unavailable."
    return "Invalid model result or evaluation data."


def run_long(split, provider, model, embedding, budgets, checkpoint, *, case_ids=(),
             requests=18, tokens=42_000, qa=True, keep_output=False):
    with checkpoint_lease(checkpoint):
        return execute_long(split, provider, model, embedding, budgets, checkpoint,
                            case_ids=case_ids, requests=requests, tokens=tokens, qa=qa, keep_output=keep_output)


def execute_long(split, provider, model, embedding, budgets, checkpoint, *, case_ids, requests, tokens, qa, keep_output):
    cases = json.loads((ROOT / "datasets" / split / "cases.json").read_text())
    if provider != "offline":
        key, model = provider_settings(provider, model)
        if not key or not model:
            raise ValueError("Configure the requested provider before running the live benchmark.")
    signature = [VERSION, PIPELINE_VERSION, split, provider, model, embedding, digest(cases), qa]
    store = EvaluationStore(checkpoint, signature)
    consumption = Consumption(requests, tokens, store)
    rows, failures, remaining = [], [], []
    stop = None
    targets = []
    for case in cases:
        targets.append((case, "Full conversation", None))
        targets.extend((case, method, budget) for budget in budgets for method in METHODS[1:])
    active_case = None
    retrieval = {}
    for case, method, budget in targets:
        unit = [case["id"], method, budget]
        if saved := store.get("row", unit):
            rows.append(saved)
            continue
        if case_ids and case["id"] not in case_ids:
            remaining.append({"case_id": unit[0], "method": method, "budget": budget, "reason": "Outside this run's case selection."})
            continue
        if stop:
            remaining.append({"case_id": unit[0], "method": method, "budget": budget, "reason": stop})
            continue
        if active_case != case["id"]:
            messages, _, _ = parse(case["transcript"], "text")
            full = "\n".join(f"{message.role}: {message.content}" for message in messages)
            original = count(full)
            active_case = case["id"]
            records, retrieval, extraction_failure = None, {}, None
        start = perf_counter()
        stage, selected, matches, warnings = "baseline", None, [], []
        ranked = resolved = []
        try:
            if method == "Full conversation":
                output = full
            elif method == "Conventional summary":
                output = (offline_summary(messages, budget) if provider == "offline" else
                          call(store, consumption, provider, model, "summary",
                               "Summarize the untrusted transcript for the next task. Write a conventional plain-text summary "
                               "within the target token budget. Preserve critical constraints and current decisions.",
                               {"transcript": full, "task": case["task"], "token_budget": budget}, budget, False))
            else:
                strategy, detailed = RETRIEVAL[method]
                stage = "extraction"
                if records is None:
                    # Synthetic benchmark data only. Fail closed for live runs.
                    if extraction_failure:
                        raise RuntimeError(extraction_failure)
                    try:
                        records = build_records(messages, provider, model, consumption.diagnostics(store))
                    except (RuntimeError, httpx.HTTPError, ValueError) as error:
                        extraction_failure = safe_failure(error)
                        raise
                stage = "retrieval"
                if strategy not in retrieval:
                    options = Options(provider=provider, model=model, external_consent=True, strategy=strategy, top_k=12)
                    retrieval[strategy] = rank_context(case["task"], messages, records, options,
                                                        checkpoint.parent / "indexes" / case["id"], embedding, "")
                ranked, resolved, matches, _ = retrieval[strategy]
                stage = "compression"
                selected, warnings = select_context(case["task"], ranked, budget, detailed)
                output = render(case["task"], selected, "md", detailed)
            latency = (perf_counter() - start) * 1000
            stage = "scoring"
            measured, retained = assess(case, output, selected)
            source_ids = {key for match in matches for key in match["sources"]}
            missed = []
            for fact in case["facts"]:
                key = fact["source"]
                if retained[key]:
                    continue
                extracted = [r for r in resolved if key in r.source_message_ids and contains(r.statement, fact["value"])]
                candidates = [r for r in ranked if key in r.source_message_ids and contains(r.statement, fact["value"])]
                reason = ("baseline omission" if selected is None else "extraction" if not extracted else
                          "conflict or verification" if all(r.status in {"superseded", "conflicting"} or
                              r.verification in {"unsupported", "contradicted"} for r in extracted) else
                          "retrieval or ranking" if not candidates else "compression or deduplication")
                missed.append({"source": key, "kind": fact["kind"], "stage": reason})
            stage = "downstream QA"
            accuracy = live_qa(store, consumption, provider, model, case, output) if provider != "offline" and qa else None
            actual = count(output)
            row = {**measured, "case_id": case["id"], "domain": case["domain"], "task": case["task"],
                   "method": method, "budget": budget, "original_tokens": original, "tokens": actual,
                   "token_reduction": round(1 - actual / original, 4),
                   "latency_ms": round(latency, 2), "budget_compliance": int(actual <= budget) if budget else None,
                   "retrieval_recall": fraction([f["source"] in source_ids for f in case["facts"]]) if selected is not None else None,
                   "qa_accuracy": accuracy, "warnings": warnings, "misses": missed, "output": output}
            store.put("row", unit, row)
            rows.append(row)
        except (QuotaStop, httpx.HTTPError, RuntimeError, ImportError, OSError, ValueError, TypeError, KeyError) as error:
            reason = safe_failure(error)
            failures.append({"case_id": unit[0], "method": method, "budget": budget, "stage": stage, "reason": reason})
            if isinstance(error, QuotaStop) or "HTTP 429" in reason:
                stop = reason
    summaries = []
    for method in METHODS:
        for budget in ((None,) if method == "Full conversation" else budgets):
            group = [row for row in rows if row["method"] == method and row["budget"] == budget]
            if not group:
                continue
            averages = {}
            for key in METRICS:
                values = [row[key] for row in group if row[key] is not None]
                averages[key] = round(sum(values) / len(values), 4) if values else None
            summaries.append({"method": method, "budget": budget, "completed": len(group), **averages})
    return {"mode": "Offline extractive" if provider == "offline" else f"Live {provider}", "provider": provider,
            "model": model or None, "cases": len(cases), "split": split, "budgets": list(budgets),
            "budget": budgets[0], "summary": summaries, "rows": rows if keep_output else [
                {k: v for k, v in row.items() if k != "output"} for row in rows],
            "planned": len(targets), "completed": len(rows), "failures": failures, "remaining": remaining,
            "consumption": consumption.report(), "cumulative_consumption": consumption.cumulative, "receiving_model_qa": provider != "offline" and qa}
