# ContextRelay architecture

```mermaid
flowchart LR
    UI[Next.js workspace] --> API[FastAPI]
    API --> IN[Branch-aware import and redaction]
    IN --> DB[(SQLite)]
    DB --> CH[Conversation chunks]
    DB --> EX[Structured extraction]
    EX --> EV[Evidence verification]
    CH --> BM[BM25]
    CH --> NN[Sentence Transformers]
    EV --> BM
    EV --> NN
    NN --> FA[(Conversation-local FAISS indexes)]
    BM --> RF[Reciprocal Rank Fusion]
    FA --> RF
    RF --> TR[Temporal resolution and weighted ranking]
    TR --> BU[Token-budget selection]
    BU --> PK[Markdown, JSON and text]
    PK --> DB
    API --> LAB[Synthetic benchmark runner]
```

## Boundaries

The Next.js server proxies `/api/v1` to FastAPI. Put both services on loopback or a trusted private network. The frontend stores preferences in browser local storage. Conversation and evaluation data live in SQLite, and FAISS indexes live under the server data directory. Index filenames are keyed by model and content digest and grouped by conversation. Deleting a conversation cascades to packages and removes its index directory.

Import normalizes transcript text, generic message arrays, and the active or selected leaf path of ChatGPT exports. Branch selection is resolved by following parent IDs backward. TXT and Markdown role markers inside fenced code remain inside the original message. Generic JSON attachment parts without text are omitted.

The offline extractor uses explicit language patterns and source spans. Gemini and Groq extract candidate records from bounded batches after per-run consent. Those calls receive transcript text including all readable messages in the chosen branch across batches. The app supplies no tools. The provider configuration is taken from validated request options and server-side environment variables.

Deterministic verification checks exact evidence, known file paths, and numbers. Paraphrases are scored via word overlap and retain a weaker verification label. A statement supported by an assistant message is grounded in the conversation, and assistant implementation claims remain unverified. Any edits are checked against the original evidence again. This verifies claims about the transcript and cannot establish the state of an external repository or service.

Ranking combines chunk and record relevance with importance, recency, confirmation and verification. RRF uses reciprocal rank with a constant of 60. Selection reserves current mandatory records first and accounts for headings, instructions and source IDs in all three serialization formats. On tight budgets, optional items can lose a trailing reason while retaining exact identifiers. Mandatory omissions are shown by record ID.

Temporal resolution compares versions, topics, token overlap and optionally semantic neighbors. A confirmed explicit correction supersedes a matching earlier record. Two confirmed version values without a correction produce an open conflict. Rejected, superseded and proposed statements can appear in labeled historical sections.

## Local operational limits

There is one FastAPI process. A process-local lock serializes package creation, record edits and deletion. SQLite foreign keys prevent dangling packages. The lock also serializes provider requests, making the scheduling policy predictable for a single user. Long benchmarks remain synchronous. Connecting untrusted users or multiple workers would require authentication, ownership scoping, transactional coordination and background jobs.
