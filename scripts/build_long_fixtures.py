"""Rebuild attributed synthetic transcripts and their hand-specified target facts."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.tokens import count

# Key, domain, next task, component, constraint, old choice, current choice,
# rejected option, failure, adjacent work. Version-like values enable temporal tests.
CASES = [
 ("billing", "development", "Implement invoice reconciliation", "invoice ledger", "Never persist full card numbers", "Python 3.10", "Python 3.12", "Kafka", "INVOICE_SPAN_MISMATCH", "coupon reporting"),
 ("sensor", "development", "Implement sampling backpressure", "sensor gateway", "Never buffer more than 256 readings per device", "Rust 1.74", "Rust 1.81", "Redis", "SENSOR_QUEUE_SATURATED", "firmware rollout"),
 ("studio", "development", "Complete the workspace permission resolver", "permission resolver", "Never grant write access through inherited read roles", "Node 18", "Node 22", "GraphQL", "ROLE_GRAPH_CYCLE", "workspace themes"),
 ("booking", "development", "Repair the calendar availability transaction", "room scheduler", "Never reveal the names of other travelers", "PostgreSQL 14", "PostgreSQL 16", "Elasticsearch", "SLOT_OVERLAP_RETRY", "receipt branding"),
 ("proxy", "debugging", "Diagnose reverse proxy upload resets", "upload proxy", "Never record upload payloads in logs", "Nginx 1.24", "Nginx 1.28", "Apache", "UPSTREAM_BODY_RESET", "cache headers"),
 ("print", "debugging", "Diagnose the label renderer UTF-8 regression", "label renderer", "Never replace non-Latin names with transliterations", "Java 17", "Java 21", "ImageMagick", "LABEL_GLYPH_MISSING", "delivery estimates"),
 ("worker", "debugging", "Trace why notification retries loop", "notification worker", "Never send delivery retries to the real recipient list during tests", "Go 1.21", "Go 1.23", "RabbitMQ", "ACK_SEQUENCE_REUSED", "template localization"),
 ("audio", "debugging", "Reproduce speaker diarization drift", "audio alignment", "Never transmit raw interview audio", "Torch 2.2", "Torch 2.5", "Whisper", "FRAME_CLOCK_DRIFT", "subtitle export"),
 ("sql", "interview", "Practice explaining the query planner", "SQL planner drills", "Never use examples containing employer data", "SQLite 3.39", "SQLite 3.46", "MySQL", "JOIN_ORDER_CONFUSION", "behavioral round"),
 ("systems", "interview", "Practice an architecture interview on rate limits", "rate limiter exercise", "Never use paid services for this exercise", "Java 17", "Java 21", "Kubernetes", "BURST_WINDOW_OFF_BY_ONE", "resume editing"),
 ("react", "interview", "Prepare to explain React state transitions", "React whiteboard prompts", "Never require a working internet connection for the mock interview", "React 17", "React 19", "Redux", "STALE_CLOSURE_DEMO", "salary negotiation"),
 ("graphs", "interview", "Review the shortest path interview exercise", "shortest path workshop", "Never introduce negative weights into Dijkstra examples", "Python 3.9", "Python 3.12", "NetworkX", "PATH_TIE_BREAK", "portfolio walkthrough"),
 ("water", "research", "Write the reproducibility notes for nitrate analysis", "nitrate monitoring", "Never publish raw household coordinates", "R 4.2", "R 4.4", "MATLAB", "DUPLICATE_SAMPLE_JOIN", "poster layout"),
 ("taxonomy", "research", "Validate the image annotation agreement study", "annotation agreement", "Never transfer participant names into the analysis notebook", "Python 3.10", "Python 3.12", "Labelbox", "RATER_LABEL_DRIFT", "poster typography"),
 ("mobility", "research", "Audit the trip aggregation analysis", "mobility survey", "Never expose trips from cells with fewer than 10 respondents", "DuckDB 0.10", "DuckDB 1.2", "Spark", "TIMEZONE_GROUP_SHIFT", "grant budget"),
 ("seeds", "research", "Analyze germination survival estimates", "seed germination study", "Never substitute missing readings with zero", "R 4.3", "R 4.5", "SPSS", "INTERVAL_CENSORING", "greenhouse supplies"),
 ("festival", "planning", "Prepare the volunteer check-in rollout", "festival check-in", "Never publish volunteer phone numbers", "Node 18", "Node 22", "Eventbrite", "OFFLINE_BADGE_COLLISION", "stage schedule"),
 ("museum", "planning", "Finalize scheduling for the audio guide pilot", "audio guide pilot", "Never release unlicensed recordings", "Python 3.10", "Python 3.12", "Airtable", "LANGUAGE_PACK_MISSING", "press outreach"),
 ("clinic", "planning", "Write a privacy-aware plan for the appointment reminder pilot", "appointment reminders", "Never send patient diagnoses in text reminders", "PostgreSQL 15", "PostgreSQL 17", "Twilio", "CONSENT_SYNC_DELAY", "staff training"),
 ("warehouse", "planning", "Plan rollout of inventory verification tablets", "inventory verification", "Never erase scans that have not synced", "Android 12", "Android 14", "Firebase", "DEVICE_CLOCK_SKEW", "safety briefing"),
]
DEV = [
 ("archive-dev", "development", "Reconcile document retention", "document archive", "Never disclose account names", "Python 3.9", "Python 3.11", "MongoDB", "ARCHIVE_KEY_DRIFT", "storage budget"),
 ("survey-dev", "research", "Review survey adjustment assumptions", "survey weights", "Never show participant addresses", "R 4.0", "R 4.3", "SAS", "WEIGHT_CLIPPING", "survey invitation"),
]
# Each review step has its own input, decision trade-off, and evidence source.
STEPS = [
 ("intake", "a duplicate entry", "an original entry and its revision", "provenance and owner"),
 ("access", "a stale permission", "one authorized and one denied actor", "role boundary"),
 ("ordering", "an event arriving out of order", "the same event before and after the cutoff", "sequence offsets"),
 ("recovery", "an interrupted write", "a killed worker during checkpointing", "replay count"),
 ("sampling", "an overrepresented group", "a balanced and a skewed sample", "stratum proportions"),
 ("retention", "an expired entry", "one case on each side of the retention window", "removal timestamps"),
 ("handoff", "an ambiguous ownership change", "a scheduled shift plus an unplanned absence", "handoff acknowledgement"),
 ("observability", "a green dashboard during a fault", "an injected failure and a successful control", "alert provenance"),
 ("compatibility", "a mismatch between client versions", "one old client and one updated client", "contract diffs"),
 ("capacity", "a queue growing without bounds", "a normal workload plus a bounded burst", "time to drain"),
 ("integrity", "a record modified after review", "a signed snapshot and a revised copy", "revision checksums"),
 ("reconciliation", "two systems disagreeing on state", "one accepted and one discarded correction", "comparison trace"),
 ("explanation", "a conclusion with missing evidence", "a reviewer and a novice interpreting the same artifact", "quoted evidence"),
 ("rollback", "a failed staged release", "a production-like dry run and a rollback drill", "recovery duration"),
 ("localization", "an unsupported language variant", "a short and a long translated label", "rendered labels"),
 ("deletion", "a request to remove one object", "an account with related objects and a control account", "deletion scope"),
 ("reporting", "a misleading aggregate", "one high-volume and one low-volume cohort", "distribution summary"),
 ("support", "a reproducibility gap", "a help request with and without reproduction steps", "support classification"),
 ("quality", "a defect that appears sporadically", "a slow path with timing variation and a repeatable control", "variance"),
 ("cutover", "a mixed deployment", "old and new workers processing the same ledger partition", "migration audit"),
]
ACTORS = ("operator", "reviewer", "maintainer", "participant", "coordinator", "auditor")
WINDOWS = ("first rehearsal", "peer review", "shadow run", "release rehearsal", "final review")


def fixture(seed, target):
    key, domain, task, project, constraint, old, new, rejected, error, adjacent = seed
    lines, facts, negatives = [], [], []

    def add(role, body):
        lines.append(f"{role}: {body}")
        return f"m{len(lines)}"

    def fact(kind, statement, question, value=None, stale=None):
        source = add("User", statement)
        facts.append(dict(kind=kind, value=value or statement, source=source, question=question, stale=stale))

    add("User", f"We need a defensible workflow for {project}. Success here means a reviewer can repeat the outcome without guessing which inputs were used.")
    add("Assistant", f"A separate discussion around {adjacent} can run in parallel. I will note assumptions before choosing implementation details.")
    add("User", f"Use {old} for {project}.")
    negatives.append({"value": old, "source": f"m{len(lines)}", "kind": "superseded"})
    add("Assistant", f"We could use {rejected} for the secondary workflow.")
    fact("constraint", constraint + ".", "What data handling constraint applies?", constraint)
    depth = 0
    milestones = set()
    while True:
        tokens = count("\n".join(lines))
        for fraction, milestone in ((0.20, 1), (0.36, 2), (0.52, 3), (0.70, 4), (0.86, 5)):
            if tokens >= target * fraction and milestone not in milestones:
                milestones.add(milestone)
                if milestone == 1:
                    fact("decision", f"Switch from {old} to {new} because the latest supported environment passed the compatibility check.",
                         "Which version is current?", new, old)
                if milestone == 2:
                    fact("requirement", f"Require a signed validation record named {key}_validation.json for every accepted run.",
                         "Which named artifact is mandatory?", f"{key}_validation.json")
                if milestone == 3:
                    source = add("User", f"Reject {rejected} for the secondary workflow.")
                    negatives.append({"kind": "rejected", "value": rejected, "source": source})
                    fact("resolved", f"The missing provenance issue was fixed by attaching {key}_source.csv.",
                         "Which artifact resolved missing provenance?", f"{key}_source.csv")
                if milestone == 4:
                    fact("error", f"The run still fails with {error} when the input changes mid-run.",
                         "Which unresolved error remains?", error)
                    add("Assistant", "We need to investigate the input checkpoint and reproduce the failure before the next rehearsal.")
                if milestone == 5:
                    add("User", "I prefer a written checklist for reviews.")
                    add("Assistant", f"We could use a dedicated approval step for {project}.")
                    fact("decision", f"Yes, use a dedicated approval step for {project}.",
                         "What did the user confirm about approvals?", "a dedicated approval step")
        if tokens >= target and len(milestones) == 5:
            break
        step, risk, probe, evidence = STEPS[depth % len(STEPS)]
        window = WINDOWS[(depth // len(STEPS)) % len(WINDOWS)]
        actor = ACTORS[(depth + len(key)) % len(ACTORS)]
        ticket = f"{key.upper()}-{100 + depth}"
        add("User", f"During the {window}, the {actor} flagged {risk} in {step} for {project}. "
            f"The ticket is {ticket}. Could we compare {probe}? We need enough detail for someone outside this conversation to repeat the check. "
            f"Please keep the {adjacent} discussion separate from this ticket.")
        add("Assistant", f"For {ticket}, stage {probe} in a separate scratch area. Start with a baseline that has never gone through {step}, "
            f"then apply the change and record {evidence}. A difference discovered after the action is more useful if we also capture the before state. "
            f"Review the artifacts with the {actor}, including the condition under which the check would be considered inconclusive. "
            f"A small sample is acceptable for diagnosis, while a broader confirmation run should happen after we know what signal to observe.\n"
            f"```text\ncheck {step} --case {ticket} --phase {depth // len(STEPS) + 1}\ncompare baseline checkpoint\n```")
        add("User", f"For {ticket}, the control needs to be observable without access to the original operator's session. "
            f"The {actor} can verify {evidence} against the rehearsal log, but cannot alter the original input. "
            f"If the scratch output only reflects the final step, leave this ticket open and attach the before-state artifact. "
            f"Separately, the {adjacent} work should be discussed in its own review.")
        if depth == 2:
            negatives.append({"kind": "irrelevant", "value": f"{adjacent} work", "source": f"m{len(lines)}"})
        depth += 1
    add("User", f"Return to the main thread next: {task}.")
    for item in facts:
        if item["stale"] is None:
            del item["stale"]
    return {"id": key, "domain": domain, "task": task, "transcript": "\n".join(lines),
            "facts": facts, "negatives": negatives, "decoys": [], "distractors": []}


if __name__ == "__main__":
    for split, seeds, lengths in (
        ("long-development", DEV, [2400, 4400]),
        ("long-evaluation", CASES, [2100, 3400, 5400, 13000, 2900, 6400, 8800, 18000,
                                    2200, 4500, 7600, 22000, 3100, 5700, 10100, 29000,
                                    2600, 3900, 7100, 15000]),
    ):
        path = ROOT / "datasets" / split / "cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([fixture(seed, target) for seed, target in zip(seeds, lengths, strict=True)],
                                   indent=2, ensure_ascii=False) + "\n")
