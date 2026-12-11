# ContextRelay

**Switch your AI, not your context.**
https://contextrelay-kappa.vercel.app/

ContextRelay is a task-aware context transfer tool for AI conversations. Instead of pasting an entire conversation into a new assistant, it generates a structured, token-budgeted context package containing the relevant requirements, technical decisions, unresolved issues, and supporting evidence.

![ContextRelay workspace](docs/screenshots/workspace.jpg)

## Why ContextRelay?

Long AI conversations accumulate useful information alongside outdated decisions, rejected suggestions, and irrelevant discussion. Moving between assistants often means manually reconstructing that context.

ContextRelay uses hybrid retrieval and evidence-based extraction to preserve what matters for the next task, while distinguishing current decisions from superseded ones.

## Features

- **Conversation import:** Import ChatGPT exports, accessible public share links, JSON message arrays, and plain-text or Markdown transcripts. Preview and select conversation branches before importing.
- **Task-aware retrieval:** Retrieve relevant context using BM25, vector similarity, or hybrid search with Reciprocal Rank Fusion (RRF).
- **Evidence tracking:** Trace extracted records back to their source messages and inspect, edit, or exclude them before export.
- **Decision resolution:** Identify confirmed requirements, superseded decisions, rejected proposals, and unresolved conflicts.
- **Token-budgeted export:** Generate portable context packages in Markdown, JSON, or plain text with configurable token limits.
- **Flexible extraction:** Use deterministic local extraction or optionally connect Groq and Gemini, with fallback and execution diagnostics.
- **Benchmark Lab:** Compare retrieval and context generation strategies using reproducible synthetic evaluation datasets.

## Architecture

```mermaid
flowchart TD
    A[Next.js workspace] --> B[FastAPI]
    B --> C[Import, normalize and redact]
    C --> D[(SQLite)]
    D --> E[Chunking and structured extraction]
    E --> F[Evidence verification]
    F --> G[BM25 retrieval]
    F --> H[Embeddings and FAISS]
    G --> I[Reciprocal Rank Fusion]
    H --> I
    I --> J[Decision resolution and ranking]
    J --> K[Token-budget allocation]
    K --> L[Context inspection and export]
```

BM25 and vector retrieval can also run independently. Neural retrieval and external LLM extraction are optional; the default configuration works with local deterministic extraction and BM25.

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| Retrieval | BM25, FAISS, Sentence Transformers, ONNX Runtime (hosted backend), RRF |
| LLM providers | Groq, Gemini (optional) |
| Context processing | LangChain document representation, evidence verification, tiktoken |
| Storage | SQLite, conversation-local FAISS indexes |
| Testing & deployment | pytest, Playwright, GitHub Actions, Docker, Render, Vercel |

## Getting Started

**Prerequisites:** Python 3.11+ and Node.js 24+.

Clone the repository and start the backend:

```bash
git clone https://github.com/Fareen1808/contextrelay.git
cd contextrelay
cp .env.example .env
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open the [application](http://127.0.0.1:3000) or the [API documentation](http://127.0.0.1:8000/docs).

For Docker-based setup, run `docker compose up --build` from the repository root after copying `.env.example` to `.env`.

### Optional: neural retrieval and LLM providers

Install `backend/requirements-neural.txt` in the backend virtual environment and cache the configured Sentence Transformers model to enable vector and hybrid retrieval. To enable Groq or Gemini extraction, configure the corresponding API key and compatible model in `.env` and restart the backend. See `.env.example` and the deployment guides for configuration details.

## How to Use

1. Import a conversation or choose a sample in the workspace.
2. Enter the next task, such as continuing an API implementation or preparing a deployment.
3. Select a retrieval strategy, extraction provider, and token budget.
4. Generate the context package and inspect its source evidence.
5. Copy or download the result for use in another AI assistant.

## Evaluation

ContextRelay includes short- and long-context synthetic benchmarks that measure annotated fact recall, constraint retention, stale information, and token-budget compliance.

The following paired offline results compare the original and optimized compact hybrid pipeline on the same 20 synthetic long-context conversations at a 500-token budget:

| Metric | Original | Optimized |
| --- | ---: | ---: |
| Annotated fact recall | 53.33% | 100% |
| Annotated precision | 95.25% | 100% |
| Mean export tokens | 394.40 | 371.85 |
| Critical constraint retention | 100% | 100% |
| Token-budget compliance | 100% | 100% |

These are corpus-specific regression results on previously inspected synthetic evaluation data, not independent evidence of general-purpose accuracy. Live LLM evaluation is limited in scope and does not establish superiority over conventional summarization.

See the [evaluation methodology](docs/LONG_CONTEXT_EVALUATION.md) and [benchmark reports](datasets/reports/) for detailed results and reproducibility.

## Testing

Run the following from the repository root after local setup:

```bash
(cd backend && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q)
(cd frontend && npm run typecheck && npm run lint && npm test && npm run build)
```

End-to-end tests are available in `frontend/e2e/`; start both services and install Chromium with `npx playwright install chromium` from `frontend/` before running `npm run test:e2e`.

## Privacy and Limitations

The local configuration stores conversations on the backend and does not require an LLM API key. External extraction requires consent and sends selected conversation text to the configured provider. Pattern-based redaction is not exhaustive; review sensitive content before export. Evidence verification establishes support within the conversation, not whether claims about external systems are true. Token counts are based on `cl100k_base` and may differ for other tokenizers.

The default local stack is intended for a single user on loopback or a trusted private network. Use the deployment configuration for hosted access.

## Documentation

- [System architecture](docs/ARCHITECTURE.md)
- [Long-context evaluation](docs/LONG_CONTEXT_EVALUATION.md)
- [Production deployment](docs/PUBLIC_DEPLOYMENT.md)
- [Render and Vercel setup](docs/FREE_HOSTING.md)
