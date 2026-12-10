# Long-context benchmark

## Evaluation design

The held-out set contains 20 synthetic conversations across software development, debugging, interview preparation, research, and project planning. Two separately authored seeds serve as development fixtures. Held-out conversations contain 2,354–29,050 cl100k tokens and average 8,783.5. Threads use scenario-specific technical details and ticketed review steps, with confirmations, changes, failures and constraints distributed across the transcript. They are generated from explicit scenario specifications and recurring review templates. They approximate workload and distractor length, and do not represent independently collected real-world conversation histories.

Each case supplies a next task, literal relevant facts, source IDs, mandatory constraints, superseded and rejected choices, irrelevant material, questions, and expected answers. The full conversation is evaluated once per case. The other five methods are evaluated at 500, 1,000, 2,000, and 4,000 target tokens. Vector and BM25 use the same structured extraction and packing pipeline with one retrieval strategy each. Compact and auditable packages share the same hybrid retrieval ranking. The offline summary is the existing first-sentence extractive baseline. The live summary and all live receiving-model questions use the same configured Groq model.

Recall checks the presence of annotated facts. Constraints, current choices and rejections receive separate checks. Precision and staleness are annotation-based proxies. Full conversation includes its historical decisions. The unsupported-claim proxy is the fraction of structured records without supported verification, with the metric left unavailable for unstructured methods. Retrieval Recall@12 checks source ID coverage of the ranked chunks. Downstream live QA uses literal expected values and stays unavailable offline. Tokens use cl100k as a receiving-input estimate. Package budget compliance is checked across export formats before packing. The report separates preparation latency from downstream answering by timing context construction and excluding QA from that metric. Cached rankings are shared across budgets and latencies include setup on first use.

## Recorded offline results

| Target | Offline summary tokens | Summary recall | Hybrid compact tokens | Compact recall | Compact constraint retention |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 497.0 | 44.17% | 394.4 | 53.33% | 100% |
| 1,000 | 927.5 | 69.17% | 772.15 | 55.83% | 100% |
| 2,000 | 1,449.9 | 87.50% | 1,364.7 | 68.33% | 100% |
| 4,000 | 1,914.65 | 97.50% | 1,949.3 | 77.50% | 100% |

The offline grid completed all 420 rows. At 500 tokens, compact hybrid used about 21% fewer receiving-input tokens than the offline extractive baseline and recalled 9.16 percentage points more annotated facts. The offline baseline retained more facts at each higher budget. The compact package's stale-version proxy was zero across these budgets.

## Live Groq pilot and quota

The billing case completed all six 500-token comparisons, including full conversation. The next conventional summary received HTTP 429 at the 1,000-token budget. Fourteen further billing comparisons were deferred and the other 19 cases remain outside the pilot. The JSON and CSV identify each completed, failed or unverified unit explicitly. Failed and deferred units do not contribute to averages.

| Method | Receiving-input tokens | Context recall | Downstream QA |
| --- | ---: | ---: | ---: |
| Full conversation | 2,375 | 100% | 100% |
| Conventional LLM summary, 500 budget | 357 | 83.33% | 83.33% |
| Hybrid compact, 500 budget | 385 | 50% | 33.33% |
| Hybrid auditable, 500 budget | 266 | 50% | 50% |

The compact package reduced receiving tokens relative to full history by 83.79% on this one case. The live summary used fewer tokens and retained more target facts than compact hybrid. Across the three pilot invocations, 14 provider requests were attempted. The provider reported 17,228 input and output tokens combined on responses with usage, including downstream QA. Calls without a reported usage value have unknown provider consumption. This small pilot does not establish a live comparison across domains or budgets.

## Failure analysis and changes

The report lists each missed source ID and its probable failure stage. These are diagnostic heuristics, not manual causal labels. Parsing kept the annotated message order on the supplied fixtures. In the final compact grid, 98 misses were classified as likely packing or deduplication losses and 76 as likely retrieval or ranking losses. Low budget space and audits carrying quotes produce different trade-offs. Auditable packing can leave additional room in Markdown because another export format reaches the cap first.

The first offline measurement retained critical constraints in 80% of compact cases at 500 tokens. Inspection found that some direct “Never …” instructions were interpreted as implementation, rejected choices, or positive replacement statements. The generalized prohibition fix brought measured compact constraint retention to 100% across budgets. Regression tests cover these distinctions.

Profiling the 29,050-token BM25 case across all four budgets identified repeated temporal resolution and token serialization. The optimized path resolves a ranked pool once, reuses it across budgets, precomputes version lookups, and short-circuits budget checks on the first exceeding format. The same local cProfile workload fell from 20.54 to 1.99 seconds. A separate verification run of the performance-only changes preserved token counts and retention metrics across the 420 rows before the prohibition fix.

## Reproduce or resume

From the repository root, install the neural dependencies and cache the configured model as described in the README. The CLI writes CSV and JSON. The default checkpoint under `backend/data/benchmark` is local and persists across invocations.

```bash
backend/.venv/bin/python scripts/build_long_fixtures.py
backend/.venv/bin/python scripts/benchmark.py --split long-evaluation --output /tmp/long-offline
backend/.venv/bin/python scripts/benchmark.py --split long-evaluation --provider groq \
  --case billing --max-requests 8 --max-provider-tokens 20000 --output /tmp/long-groq
```

Use the same checkpoint to resume completed work. Use `--case` repeatedly to select a tranche, and `--budgets` to restrict the grid. Retain the default full grid for a comparable study. `--keep-output` includes the method outputs in a local report. Live output and successful extraction batches are cached by provider, model and exact prompt. Only completed rows enter live metrics. Rate-limit failures and capped remaining work are recorded in the report. The request and estimated token caps apply to each invocation, with cumulative actual reported usage retained by checkpoint. Avoid simultaneous runs with different checkpoints on the same provider quota.

Use [the offline report](../datasets/reports/long-offline.json), [the live pilot](../datasets/reports/long-groq.json), or the Benchmark Lab to inspect per-case results. The live pilot used `openai/gpt-oss-120b`. No model output from an offline fallback was counted as a live result.
