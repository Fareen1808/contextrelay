# ContextRelay progress

## Completed

- Branch-aware TXT, Markdown, generic JSON and ChatGPT JSON import, preview and SQLite storage.
- Local extractive mode and configurable Gemini/Groq structured extraction with evidence checks.
- Turn, fixed-window and sliding-window chunking, BM25, FAISS, neural retrieval, rank fusion and optional cross-encoding.
- Task-aware scoring, decision history, conflict labeling, privacy controls, and budget verification for Markdown, text and JSON.
- Seven Next.js screens with import, source review, editing, downloads, settings and a benchmark lab.
- Twenty synthetic evaluation conversations, a separate development fixture, and measured offline reports for BM25 and hybrid retrieval.

## Verification

- Fifteen backend tests passed locally, including the pretrained neural integration test.
- Hybrid retrieval also ran through the locally hosted FastAPI API with the cached neural model.
- Frontend lint, type checking, two unit tests, the production build and two local Chrome smoke tests passed. A separate Chrome run verified Benchmark Lab and CSV download.
- Docker Compose v5.8.1 validated the configuration. Container runtime testing was unavailable on this machine.
- Both 20-case benchmarks completed. See [BM25](datasets/reports/offline-bm25.json) and [hybrid](datasets/reports/offline-hybrid.json).
- Live Gemini, Groq and optional cross-encoder inference require configured models and remain unverified.

## Phase commits

| Phase | Commit |
| --- | --- |
| Local foundation and imports | `188bd7f` |
| Extraction and retrieval | `f08460b` |
| Context selection and API | `aca4ad1` |
| Reproducible evaluation | `ec0555c` |
| Neural verification and backend tests | `7a49a29` |
| Responsive Next.js workspace | `d4eb849` |

## Known limitations

The benchmark fixtures are short and patterned. Structured exports used more tokens than both baselines while preserving all annotated constraints. Token estimates use cl100k_base. Temporal resolution is heuristic and implementation claims require supporting evidence. See [architecture and operational limits](docs/ARCHITECTURE.md).

## Delivery

The repository is built directly in the local workspace. The delivery ZIP is generated from tracked source with `git archive`.
