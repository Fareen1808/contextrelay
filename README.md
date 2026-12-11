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

## Import a shared ChatGPT conversation

In **Import conversation**, choose **Import link** and paste an accessible `https://chatgpt.com/share/<id>` URL. Choose whether to redact common credentials and email addresses, then select **Fetch Conversation**. Review the title, roles, messages and token count before importing. After saving, select **Generate context** and choose Groq and hybrid retrieval if configured.

Anyone with a public share link may be able to view the conversation. ContextRelay reads the share anonymously over HTTPS. When HTTPX only receives a social preview, the optional Playwright fallback opens the same URL in an isolated Chromium context. It cross-checks structured frame IDs against the visible transcript and shows a warning if the result cannot be fully verified. Each save rechecks the preview, and shared snapshots with an existing link ID or identical transcript are rejected as duplicates. For an inaccessible share or an unsupported page format, use **Paste Text** for content you can already access. [OpenAI sharing guidance](https://help.openai.com/en/articles/7925741-sharing-conversations-and-scheduled-tasks-in-chatgpt)

### Enable the browser fallback

```bash
cd backend
.venv/bin/pip install -r requirements-browser.txt
.venv/bin/python -m playwright install chromium
```

Set `RELAY_CHROMIUM_PATH` to use an installed Chromium or Chrome executable. Set `RELAY_SHARE_BROWSER=0` for HTTPX-only import. For Compose, use `INSTALL_SHARE_BROWSER=true docker compose up --build`. The browser connects only to the validated public share document. It blocks redirects, page scripts, and subresources, so a transcript requiring client-side loading can be incomplete. The preview reports the fetch and parse methods, role counts, latency, and any completeness warning. Attachment entries include available metadata and do not include file contents.

## Extraction and export

The pipeline uses adjacent messages to connect assistant proposals with later user approval or rejection. Explicit user instructions govern the current state, and version changes can supersede earlier decisions and stack references. Reported implementation and unresolved errors have separate sections. The compact export leaves out superseded records and keeps unresolved conflicts under open questions. Enable **Include source quotes and decision history in export** under advanced generation settings for detailed provenance.

**Execution diagnostics** shows the requested and executed provider, returned model, fallback reason, cumulative LLM latency, any reported token usage, and the retrieval and embedding strategy. External extraction still requires consent. If the model is unavailable or returns invalid output after retries, generation uses local rules and reports the fallback.

Run the synthetic regression offline, then opt in to a live Groq check with `RELAY_GROQ_KEY` and `RELAY_GROQ_MODEL` configured:

```bash
cd backend
.venv/bin/python -m pytest -q tests/test_context_regression.py
RELAY_TEST_GROQ=1 .venv/bin/python -m pytest -q tests/test_context_regression.py -k groq
```

## Long-context benchmark

The Benchmark Lab displays measured results for the 20-case held-out suite at 500, 1,000, 2,000, and 4,000 tokens. Load the recorded offline report or the partial live Groq pilot, or run and resume the suite from the Lab. Reports include case-level misses, provider consumption and unverified runs. The offline results show an advantage for compact hybrid at 500 tokens against an extractive baseline. The one-case live comparison favored the conventional LLM summary.

See the [methodology, results and failure analysis](docs/LONG_CONTEXT_EVALUATION.md) for reproducible commands. The final quality pass compares the frozen and optimized versions without changing the held-out annotations. At 500 tokens the optimized compact hybrid retained all annotated facts on the offline suite and preserved every annotated critical constraint across budgets. The live benchmark remains limited by quota. [Quality pass and paired measurements](docs/CONTEXT_QUALITY.md) For an isolated public demo and an authenticated private workspace, see [production deployment and smoke tests](docs/PUBLIC_DEPLOYMENT.md). For a no-card portfolio demo, see [Render Free and Vercel Hobby setup](docs/FREE_HOSTING.md).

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

The checked-in offline reports reflect the initial release and use 20 held-out synthetic conversations from five domains. The conventional baseline takes first sentences up to the requested budget. Live mode uses a conventional LLM summary and one receiving model for the same questions across methods. Run live evaluations only after configuring a provider and understanding that the held-out synthetic transcripts are sent to it.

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
