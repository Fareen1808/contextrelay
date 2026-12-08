"""Write hand-authored synthetic benchmark scenarios as annotated transcripts."""
import json
from pathlib import Path

CASES = [
    ("api-cache", "software development", "Implement caching for the catalog endpoint", "Catalog API",
     "customer IDs in cache keys", "Redis 6", "Redis 7", "catalog cache library requires it",
     "GET /v2/catalog uses a TTL of 45 seconds", "Memcached", "CachePolicy.py", "integration test for empty keys", "change the marketing colors"),
    ("schema", "software development", "Continue schema migration for the finance dataset", "finance data model",
     "delete historical invoices", "PostgreSQL 14", "PostgreSQL 16", "the managed database was upgraded",
     "ledger_entries must retain a 90 day rollback path", "MongoDB", "ledger.sql", "backfill the historical currency column", "update the dashboard icon"),
    ("mobile", "software development", "Update the Android build configuration", "offline Android client",
     "sync location without consent", "Gradle 7", "Gradle 8", "the plugin demands it",
     "assembleRelease must use minSdk 26", "Ionic", "build.gradle", "test low-storage behavior", "pick a new launch illustration"),
    ("consumer", "software development", "Implement idempotency in the payments consumer", "payments consumer",
     "log card references", "RabbitMQ 3.11", "RabbitMQ 4.0", "operations standardized the broker",
     "payments.created requires a deduplication window of 180 seconds", "Kafka", "consumer.py", "verify redelivery", "rename the team wiki"),
    ("recovery", "debugging", "Diagnose startup failures on the indexing worker", "search index worker",
     "rebuild the production shard during business hours", "Python 3.10", "Python 3.12", "the package wheels require it",
     "reindex reports FileNotFoundError when shard_manifest.json is missing", "Elasticsearch", "worker.py", "reproduce with a partial shard", "update slide typography"),
    ("uploads", "debugging", "Fix the upload retry loop for the object gateway", "object storage gateway",
     "retry an upload after a checksum mismatch", "Nginx 1.24", "Nginx 1.28", "the staging image changed",
     "upload retries return HTTP 413 at 32 MB", "Traefik", "proxy.conf", "capture the Retry-After header", "choose a product name"),
    ("queue-timeout", "debugging", "Investigate the background invoice timeout", "invoice rendering",
     "disconnect the production worker during collection", "Celery 5.2", "Celery 5.5", "the current broker needs it",
     "invoice generation fails with SoftTimeLimitExceeded after 75 seconds", "Dramatiq", "tasks.py", "inspect the PDF rendering duration", "edit the monthly newsletter"),
    ("sync-clock", "debugging", "Fix clock drift in synchronization", "desktop file synchronization",
     "overwrite files with duplicate checksums", "Rust 1.78", "Rust 1.85", "the lockfile upgraded",
     "clock drift larger than 120 seconds returns STALE_CLOCK", "Go", "sync.rs", "test daylight saving transitions", "change the website footer"),
    ("probability", "learning", "Plan exercises on conditional probability", "probability course",
     "require prior calculus", "Python 3.10", "Python 3.12", "classroom machines were upgraded",
     "conditional probability exercises use a 24-card deck", "Mathematica", "probability.py", "write an answer key", "order classroom markers"),
    ("sql-training", "learning", "Build exercises about SQL joins", "data analyst onboarding",
     "use customer records in exercises", "SQLite 3.35", "SQLite 3.45", "the sample dataset requires it",
     "the SQL joins exercise must include 8 unmatched rows", "Snowflake", "joins.sql", "add an answer key for left joins", "plan the office welcome lunch"),
    ("git-course", "learning", "Write the lesson about Git merge behavior", "Git fundamentals course",
     "use shared production history", "Git 2.34", "Git 2.43", "the classroom image changed",
     "the Git merge example uses 4 commits on feature branches", "Mercurial", "lesson.md", "record a merge demonstration", "pick workshop stickers"),
    ("stats-lab", "learning", "Prepare a lab on bootstrap confidence intervals", "statistics lab",
     "publish student submissions", "R 4.2", "R 4.4", "campus updated the lab image",
     "bootstrap confidence intervals use 5000 resamples", "SPSS", "bootstrap.R", "write an interpretation prompt", "buy spare adapters"),
    ("energy-study", "research", "Analyze the solar output measurement protocol", "solar panel field study",
     "collect household addresses", "Pandas 1.5", "Pandas 2.2", "the data team standardized it",
     "solar output readings must be aggregated every 15 minutes", "Spark", "solar.py", "document the missing-data rule", "order conference posters"),
    ("survey", "research", "Plan the customer satisfaction survey analysis", "anonymous service research",
     "store respondent names", "R 4.1", "R 4.3", "the analysis package dropped old builds",
     "satisfaction survey analysis uses a threshold of 60 responses", "Tableau", "survey.R", "investigate response bias", "review the event badge design"),
    ("urban-notes", "research", "Summarize pedestrian count methodology", "intersection traffic study",
     "retain raw video recordings", "Python 3.9", "Python 3.12", "the processing laptop changed",
     "pedestrian counting uses 10 minute observation blocks", "MATLAB", "protocol.md", "resolve ambiguous crossing events", "plan printed invitations"),
    ("catalog-study", "research", "Validate the library citation sampling approach", "library digitization study",
     "store the names of borrowing patrons", "Zotero 6", "Zotero 7", "the export parser targets the new version",
     "citation sampling requires 240 records stratified by decade", "Mendeley", "citations.csv", "annotate duplicate editions", "choose a banner image"),
    ("workshop", "project planning", "Plan venue capacity for the developer workshop", "developer workshop",
     "collect accessibility information in public sheets", "Zoom 5", "Zoom 6", "the organization updated its rooms",
     "workshop venue capacity must cover 84 seats", "Webex", "venue.md", "confirm wheelchair clearance", "choose swag quantities"),
    ("print-run", "project planning", "Plan the print run for orientation guides", "orientation materials",
     "print personal contact numbers", "Inkscape 1.2", "Inkscape 1.4", "the print team can open that format",
     "the orientation print run requires 320 copies", "Illustrator", "layout.svg", "obtain the paper proof", "move the onboarding call"),
    ("migration-plan", "project planning", "Schedule the DNS migration window", "DNS cutover",
     "make service changes during peak demand", "Terraform 1.5", "Terraform 1.10", "the module was updated",
     "the DNS migration needs a 60 minute rollback window", "Pulumi", "dns.tf", "confirm registrar access", "refresh the team headshots"),
    ("festival", "project planning", "Finalize volunteer scheduling for the film festival", "local film festival",
     "publish volunteer phone numbers", "Nextcloud 27", "Nextcloud 30", "the volunteer portal was upgraded",
     "volunteer scheduling requires 18 ushers per evening", "Trello", "volunteers.csv", "find coverage for opening night", "finalize the poster typeface"),
]


def case(item):
    key, domain, task, project, prohibited, old, current, why, requirement, decoy, file, pending, irrelevant = item
    topic, value = current.rsplit(" ", 1)
    variant = len(key) % 4
    option = [f"We could use {decoy} for the project.", f"I suggest using {decoy}.",
              f"Should we try {decoy}?", f"Consider {decoy} if timing allows."][variant]
    correction = [f"Switch to {current} because {why}.", f"Use {current} instead because {why}.",
                  f"Correction: use {current} because {why}.", f"Move to {current} because {why}."][variant]
    transcript = [
        f"User: Build a plan for the {project}.", f"User: Use {old}.",
        f"Assistant: {option}", f"User: Global constraint: never {prohibited}.",
        f"User: {correction}", f"User: Require this behavior: {requirement}.",
        f"Assistant: The working notes are in {file}.", f"User: Reject using {decoy}.",
        f"User: Pending: {pending}.", f"User: We also need to {irrelevant}.",
        f"Assistant: We could still use {old} on a different deployment.",
    ]
    if variant == 0:
        transcript.append("User: Use the review checklist on Friday.")
        transcript.append("User: Use the review checklist on Monday.")
    return {
        "id": key, "domain": domain, "task": task, "transcript": "\n".join(transcript),
        "facts": [
            {"value": prohibited, "source": "m4", "kind": "constraint", "question": "What action is prohibited?"},
            {"value": current, "source": "m5", "kind": "decision", "question": f"What {topic} version is current?", "stale": old},
            {"value": requirement, "source": "m6", "kind": "requirement", "question": "Which exact task-specific requirement was specified?"},
            {"value": file, "source": "m7", "kind": "code", "question": "Where are the working notes?"},
            {"value": pending, "source": "m9", "kind": "pending", "question": "Which task remains pending?"},
        ],
        "decoys": [decoy],
        "distractors": [irrelevant],
    }


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "datasets/evaluation/cases.json"
    path.write_text(json.dumps([case(item) for item in CASES], indent=2, ensure_ascii=False) + "\n")
