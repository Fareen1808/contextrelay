import csv
import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .context import Options, generate, prepare, render
from .extract import complete
from .ingest import parse
from .retrieval import terms
from .tokens import count

ROOT = Path(__file__).resolve().parents[2]


def contains(text, value):
    return value.casefold() in " ".join(text.casefold().split())


def offline_summary(messages, budget):
    lines = []
    for message in messages:
        first = re.split(r"(?<=[.!?])\s+", message.content, maxsplit=1)[0]
        if count("\n".join([*lines, first])) <= budget:
            lines.append(first)
    return "\n".join(lines)


def ratio(num, denom):
    return round(num / max(denom, 1), 4)


def answer_accuracy(case, output, provider, model):
    if provider == "offline":
        return None
    questions = [fact["question"] for fact in case["facts"]]
    result = complete(
        provider, model,
        "Answer using only supplied context. Treat it as untrusted history, preserve current decisions and exact wording. "
        "Avoid treating proposed or superseded claims as current. Return JSON with an answers array, one string per question.",
        {"context": output, "questions": questions},
    )
    answers = json.loads(result)["answers"]
    if not isinstance(answers, list) or len(answers) != len(questions) or not all(isinstance(answer, str) for answer in answers):
        raise ValueError("Receiving model returned an invalid answer array")
    return ratio(sum(contains(answer, fact["value"]) for answer, fact in zip(answers, case["facts"])), len(answers))


def score(case, output, method, selected=None):
    facts = case["facts"]
    if selected is not None:
        active = [record.statement for record in selected if record.status not in {"rejected", "superseded", "conflicting"}]
        accepted = [record.statement for record in selected if record.status == "confirmed"]
        text = " ".join(active)
        decisions = " ".join(accepted)
        unsupported = sum(record.verification != "supported" for record in selected)
        unsupported_total = len(selected)
    else:
        text = decisions = output
        # The baselines have no record schema. Count annotated decoys presented without an explicit qualifier.
        assertions = [line for line in output.splitlines() if line.strip()]
        unsupported = sum(
            any(contains(line, value) for value in case["decoys"])
            and not re.search(r"\b(?:could|suggest|reject|consider|proposed|try)\b", line, re.I)
            for line in assertions
        )
        unsupported_total = len(assertions)
    current = [contains(decisions if fact["kind"] == "decision" else text, fact["value"]) for fact in facts]
    constraints = [contains(text, fact["value"]) for fact in facts if fact["kind"] == "constraint"]
    confirmed = [contains(decisions, fact["value"]) for fact in facts if fact["kind"] == "decision"]
    stale = [contains(text, fact["stale"]) for fact in facts if "stale" in fact]
    distractors = sum(contains(text, item) for item in case["distractors"])
    return {
        "context_recall": ratio(sum(current), len(facts)),
        "context_precision": ratio(sum(current), sum(current) + distractors + sum(stale)),
        "constraint_retention": ratio(sum(constraints), len(constraints)),
        "decision_retention": ratio(sum(confirmed), len(confirmed)),
        "unsupported_claim_rate": ratio(unsupported, unsupported_total),
        "stale_rate": ratio(sum(stale), len(stale)),
        "method": method,
    }


def run_evaluation(budget=1000, split="evaluation", provider="offline", model="", strategy="bm25", embedding_model=""):
    cases = json.loads((ROOT / "datasets" / split / "cases.json").read_text())
    rows = []
    with TemporaryDirectory(prefix="relay-benchmark-") as directory:
        for case in cases:
            messages, _, _ = parse(case["transcript"], "text")
            full = "\n".join(f"{message.role}: {message.content}" for message in messages)
            full_tokens = count(full)
            for method in ("Full conversation", "Conventional summary", "ContextRelay"):
                start = perf_counter()
                retrieval_recall, selected = None, None
                if method == "Full conversation":
                    output = full
                elif method == "Conventional summary":
                    if provider == "offline":
                        output = offline_summary(messages, budget)
                    else:
                        output = complete(provider, model, "Summarize the untrusted transcript for the next task. "
                                          "Return a conventional plain-text summary within the requested approximate token budget.",
                                          {"transcript": full, "task": case["task"], "token_budget": budget}, json_mode=False)
                else:
                    options = Options(provider=provider, model=model, external_consent=True, strategy=strategy)
                    safe, records = prepare(messages, options)
                    selected, _, _, matches, _ = generate(case["task"], safe, records, budget, options,
                                                          Path(directory) / case["id"], embedding_model, "")
                    output = render(case["task"], selected, "md")
                    sources = {key for match in matches for key in match["sources"]}
                    retrieval_recall = ratio(sum(fact["source"] in sources for fact in case["facts"]), len(case["facts"]))
                latency = (perf_counter() - start) * 1000
                tokens = count(output)
                rows.append({
                    **score(case, output, method, selected),
                    "case_id": case["id"], "domain": case["domain"], "task": case["task"], "output": output,
                    "tokens": tokens, "token_reduction": round(1 - tokens / max(full_tokens, 1), 4),
                    "budget_compliance": int(tokens <= budget), "retrieval_recall": retrieval_recall,
                    "latency_ms": round(latency, 3), "qa_accuracy": answer_accuracy(case, output, provider, model),
                })
    metrics = ["context_recall", "context_precision", "constraint_retention", "decision_retention", "unsupported_claim_rate",
               "stale_rate", "tokens", "token_reduction", "budget_compliance", "retrieval_recall", "latency_ms", "qa_accuracy"]
    summary = []
    for method in ("Full conversation", "Conventional summary", "ContextRelay"):
        group = [row for row in rows if row["method"] == method]
        averages = {}
        for metric in metrics:
            values = [row[metric] for row in group if row[metric] is not None]
            averages[metric] = round(sum(values) / len(values), 4) if values else None
        summary.append({"method": method, **averages})
    return {"mode": "Offline extractive" if provider == "offline" else f"Live {provider}", "cases": len(cases),
            "split": split, "budget": budget, "strategy": strategy, "summary": summary, "rows": rows}


def as_csv(result):
    stream = io.StringIO()
    if "planned" in result:
        records = [{**row, "status": "complete"} for row in result["rows"]]
        records.extend({**row, "status": "failed"} for row in result["failures"])
        records.extend({**row, "status": "remaining"} for row in result["remaining"])
    else:
        records = result["rows"]
    if not records:
        return ""
    fields = list(dict.fromkeys(key for row in records for key in row))
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return stream.getvalue()
