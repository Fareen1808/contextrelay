# ContextRelay

**Switch your AI, not your context.**

ContextRelay turns an AI conversation into a source-grounded context package for a specific next task. It keeps confirmed requirements, exact identifiers, evidence, and decision history available across assistants. The same conversation can produce different packages for authentication, deployment, or another task.

## Workspace preview

![ContextRelay generation workspace showing source evidence and the exported context](docs/screenshots/workspace.jpg)

[View the landing page screenshot](docs/screenshots/landing.jpg).

## Run locally

Requires Python 3.11 or newer and Node.js 24 or newer. CI uses Python 3.12 and Node 24.

```bash
cp .env.example .env
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal at the repository root:

```bash
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open [ContextRelay](http://127.0.0.1:3000). Choose **Import conversation**, select **Try a sample**, and import the preview. In **Generate context**, try “Continue implementing JWT authentication” and “Deploy the release dashboard using Docker Compose.” The middle panel lists retrieved chunks and their scores. In **Context inspector**, select source IDs to inspect the original messages and edit or exclude records before exporting.

The API reference is available at [FastAPI OpenAPI docs](http://127.0.0.1:8000/docs). The Next.js server proxies `/api/v1` to `http://127.0.0.1:8000` by default. Set `RELAY_API_ORIGIN` before building to change it. Both services are intended for a single user on loopback or a trusted private network.

### Environment and model setup

| Variable | Purpose |
| --- | --- |
| `RELAY_DATA_DIR` | SQLite and FAISS storage. Relative paths resolve from the backend working directory. |
| `RELAY_GEMINI_KEY`, `RELAY_GEMINI_MODEL` | Gemini key and a Gemini model supporting JSON output. |
| `RELAY_GROQ_KEY`, `RELAY_GROQ_MODEL` | Groq key and a chat model supporting JSON mode. |
| `RELAY_EMBEDDING_MODEL` | Sentence Transformers model name or an existing local model path. Default is `sentence-transformers/all-MiniLM-L6-v2`. |
| `RELAY_RERANK_MODEL` | Optional cross-encoder name or local model path. Empty disables the rerank option. |
| `RELAY_TOKENIZER_FILE` | Optional absolute path to the official cl100k_base asset. Used for fully offline tokenization. |
| `RELAY_API_ORIGIN` | Backend origin used by the frontend build. |

The default path uses local deterministic extraction and BM25. To enable neural retrieval, install and cache the model before starting the backend:

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-neural.txt
python -c 'from sentence_transformers import SentenceTransformer; SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")'
```

Select **Vector** or **Hybrid** in Settings or under Advanced configuration. Neural search needs the configured model in the Hugging Face cache or on disk. Set `HF_HOME` to choose a cache directory, and use `HF_HUB_OFFLINE=1` after populating it to prevent network lookups. A cold cl100k_base installation also downloads a tokenizer asset. To prepare it for an offline machine, use:

```bash
mkdir -p backend/data
curl -fsSL https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken -o backend/data/cl100k_base.tiktoken
export RELAY_TOKENIZER_FILE="$PWD/backend/data/cl100k_base.tiktoken"
```

Gemini and Groq remain optional. Set the key and a compatible model in the root `.env`, restart FastAPI, and select the provider when generating. See [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output) and [Groq structured output](https://console.groq.com/docs/structured-outputs).

### Docker

```bash
docker compose config --quiet
docker compose up --build
# To include the neural retrieval dependencies:
INSTALL_NEURAL=true docker compose up --build
```

The Compose stack binds both published ports to loopback and stores state in a named volume. The embedding weights download on the first neural request unless already in the volume. The baseline image uses BM25 and deterministic extraction.

## Example

```text
User: Use Java 21.
Assistant: We could try PostgreSQL.
User: Switch to Java 17 because of runner compatibility.
User: Require JWT on /api/releases.
```

For the task “Continue release API authentication,” the resulting package can contain:

```markdown
## Current objective
Continue release API authentication

## Confirmed requirements
- Require JWT on /api/releases. [confirmed · supported · m4]

## Technical decisions
- Switch to Java 17 because of runner compatibility. [confirmed · supported · m3]

## Superseded decisions
- Use Java 21. [superseded · supported · m1]
```

## Implementation

- **Frontend** uses Next.js App Router, React, TypeScript, Tailwind CSS, Lucide, React Hook Form, Zod, and Recharts.
- **Backend** uses FastAPI, Pydantic, SQLAlchemy, SQLite, and Uvicorn.
- **Context engine** uses a LangChain document representation, Sentence Transformers, FAISS, BM25, reciprocal rank fusion, optional cross-encoding, evidence verification, temporal decision resolution and tiktoken serialization checks.

```mermaid
flowchart LR
    A[Conversation and selected branch] --> B[Normalize and redact]
    B --> C[Chunk messages and extract records]
    C --> D[Verify evidence and retrieve by task]
    D --> E[Resolve decisions and rank context]
    E --> F[Fit and verify full export budget]
    F --> G[Inspect, edit, copy or download]
```

Read the [architecture](docs/ARCHITECTURE.md), [GenAI concepts](docs/GENAI_CONCEPTS.md), and [interview guide](docs/INTERVIEW_GUIDE.md).

## Tests and benchmarks

```bash
# From the repository root
(cd backend && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q)
(cd backend && RELAY_TEST_NEURAL=1 .venv/bin/python -m pytest -q)
(cd frontend && npm run typecheck && npm run lint && npm test && npm run build)
(cd frontend && npx playwright install chromium && npm run test:e2e)

backend/.venv/bin/python scripts/benchmark.py --output /tmp/relay-bm25
backend/.venv/bin/python scripts/benchmark.py --strategy hybrid --output /tmp/relay-hybrid
backend/.venv/bin/python scripts/benchmark.py --split development --output /tmp/relay-dev
```

Run the backend and frontend on ports 8000 and 3000 before Playwright. Set `RELAY_CHROMIUM_PATH` to use an installed Chromium executable. The neural test requires the model and neural dependencies. The CLI writes JSON and CSV results. Benchmark Lab offers the same comparisons and shows individual outputs.

The offline reports use 20 held-out synthetic conversations from five domains. The conventional baseline takes first sentences up to the requested budget. Live mode uses a conventional LLM summary and one receiving model for the same questions across methods. Run live evaluations only after configuring a provider and understanding that the held-out synthetic transcripts are sent to it.

| Method | Recall | Precision | Constraints | Decisions | Stale rate | Mean Markdown tokens | Budget compliance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full conversation | 100% | 71.4% | 100% | 100% | 100% | 131.85 | 100% |
| Conventional offline summary | 100% | 71.4% | 100% | 100% | 100% | 108.65 | 100% |
| ContextRelay with BM25 | 73% | 83.2% | 100% | 80% | 35% | 205.55 | 100% |
| ContextRelay with hybrid retrieval | 84% | 77.7% | 100% | 100% | 55% | 254.45 | 100% |

These measurements use a 1,000-token budget. BM25 retrieval Recall@12 was 72%, and hybrid Recall@12 was 100%. The structured exports use more tokens than both baselines on these short fixtures. Unsupported-claim rates are annotation-based proxies. The [BM25 report](datasets/reports/offline-bm25.json) and [hybrid report](datasets/reports/offline-hybrid.json) include latency, token reduction, and individual outputs. Downstream QA was left unmeasured offline.

## Privacy and limitations

Imported data stays local by default. Redaction covers common credentials, bearer tokens and email addresses using patterns, so review the export before sharing. Deleting a conversation in Overview also deletes its packages and vectors. External extraction requires per-run consent and sends the selected branch's text in chunks. Transcript text is treated as untrusted data and cannot configure or execute tools.

Exported counts use cl100k_base and are estimates for receiving models with other tokenizers. Weak or implicit corrections may require manual review. Text parsing depends on recognizable role markers. Multimodal attachments are represented only by supported text parts. The evidence checker traces transcript support and cannot independently verify implementation progress. The two cloud providers and optional reranker require separately configured models. Ollama is outside this version.
