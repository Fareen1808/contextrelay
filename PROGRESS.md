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
| Release verification and documentation | `d22f3ce` |

## Known limitations

The benchmark fixtures are short and patterned. Structured exports used more tokens than both baselines while preserving all annotated constraints. Token estimates use cl100k_base. Temporal resolution is heuristic and implementation claims require supporting evidence. See [architecture and operational limits](docs/ARCHITECTURE.md).

## Delivery

The repository was built directly in the local workspace. GitHub accepted the release on `origin/main`, and `git ls-remote` returned release commit `d22f3ce7dc01f82d600cabfffcb063f43c96bb37`. This delivery record follows that release.

The source ZIP lives in the repository's parent directory as `contextrelay-source.zip`. It is generated from tracked source with `git archive` and checked against the working tree. Dependencies, caches, databases, Git metadata and local environment files are excluded.

## Shared-link transcript reconciliation

- Added an optional anonymous Chromium fallback for ChatGPT shares whose HTTPX response contains only metadata.
- The supplied capture contained eight message frames and seven recovery UI rows. The importer matches the eight frame IDs to the visible conversation, takes assistant content from the visible Markdown root, and preserves available attachment metadata.
- Import diagnostics identify the fetch and parse paths, role counts, elapsed time and completeness. The backend caps the browser response, pins Chromium to a public address, and blocks redirects and subresources.
- Verified the actual public share through the ContextRelay UI with an isolated local database. Saved and live captures agreed on all eight IDs, roles, content words and order after Markdown punctuation and link destinations were normalized. The transcript contained four user and four assistant messages.
- Live Groq and hybrid FAISS generation succeeded after the real UI import. A second live UI import also succeeded, but the repeated Groq generation received HTTP 429 and used the reported offline fallback.
- Passed 49 backend tests with live Groq and neural retrieval enabled, two frontend unit tests, and all three Chrome smoke tests. Frontend lint, type checking, the production build and Compose configuration validation passed.

## Long-context evaluation

- Added 20 held-out synthetic conversations and two development fixtures with annotated tasks, sources, constraints, decisions, supersessions, rejections, and QA targets.
- Completed 420 offline comparisons. The Groq pilot completed six comparisons on one case, then hit HTTP 429. No offline fallback entered the live report.
- Successful provider extraction persists across application generations. The benchmark persists completed rows, valid extraction batches, provider responses and cumulative usage. Requests use bounded retry with jitter and honor Retry-After within the wait ceiling.
- The benchmark exposed a prohibition classification bug and repeated temporal-resolution work. Fixed both and remeasured the offline grid. See [results and failure analysis](docs/LONG_CONTEXT_EVALUATION.md).
- Added an authenticated TLS proxy configuration for an operator-managed public host. No internet-facing deployment was made.
- Verified all 55 backend tests, including opt-in Groq and neural tests, both frontend unit tests and all three Chrome smoke tests. Also checked the Benchmark Lab's measured report, budget chart, and CSV download, and validated the Compose configuration.

## Final context quality freeze

- Traced retained and omitted facts on the development fixtures. Fixed pre-packing loss of verified resolutions and budget displacement of current decisions and unresolved technical state.
- Added overlapping long-turn and encoder windows, deeper grounded retrieval, exact technical deduplication, and a shorter compact format. Preserved auditable exports, source evidence, and mandatory-budget warnings.
- Re-ran all 420 offline rows against the unchanged, previously inspected held-out corpus. Compact hybrid recall rose from 53.33% to 100% at 500 tokens while average export size fell from 394.4 to 371.85 tokens. Critical constraint retention and budget compliance remained at 100% at every tested budget. Raw chunk Recall@12 decreased.
- Added opt-in grounded synthesis by record ID. A live development probe preserved recall, added 1,251 reported provider tokens, and used two more receiving tokens than deterministic packing. Deployment defaults remain deterministic.
- The live quality pilot reused existing caches and completed all six methods on billing and SQL interview preparation. Groq returned HTTP 429 on research QA. The report has 12 measured rows, one failed row, and 107 unverified rows. Provider fallbacks are excluded from measured live rows. [Final measurements and analysis](docs/CONTEXT_QUALITY.md)


## Production preparation

- Added isolated, expiring demo sessions with synthetic conversations and separate SQLite databases, extraction caches, and vector indexes.
- Added persistent demo request limits and Groq reservations, same-origin mutation checks, and measured-report access without public benchmark execution.
- Added a two-host Caddy and Compose setup with a separate authenticated private workspace, backend-only credentials, and optional Chromium. See [deployment commands and smoke tests](docs/PUBLIC_DEPLOYMENT.md).
- Verified 66 backend tests including live Groq and neural retrieval, frontend regressions and a standalone local HTTPS demo/private smoke test. Docker Compose and Caddy configuration validation passed. The hosted deployment is pending.


## Free portfolio deployment

- Added a Render Free backend image and Vercel Hobby same-origin proxy, separate from the full Compose deployment.
- Verified Linux amd64 Docker peaks of 159.0 MiB for BM25 and 255.8 MiB for quantized MiniLM ONNX with FAISS against a 512 MiB cap and no swap. The hosted profile defaults to BM25 and supports hybrid as an opt-in.
- Verified live Groq extraction in the hosted profile with a synthetic fixture. The [free deployment guide](docs/FREE_HOSTING.md) covers dashboard setup, temporary storage, runtime limits, and smoke tests.
