# Final context quality pass

The offline rerun uses the same 20 conversations, annotations, six methods, four budgets, and metric definitions as commit `d5ae0a0`. The held-out dataset blob is unchanged. Its earlier aggregate results and failure analysis had already been inspected, so the rerun is a paired regression comparison. It does not replace a fresh independent test.

## Development trace

The two development fixtures localized misses at different stages. The archive incident resolution at `m24` and the survey resolution at `m33` were extracted and verified. Both were then filtered out of the old ranking pool even at 4,000 tokens. The current version choices and unresolved errors appeared in the pool but were often displaced at 500 and 1,000 tokens by broad discussion. Temporal resolution had already correctly separated the earlier version from the current version. The final renderer could not recover facts lost before allocation.

An additional development stress case put a late error identifier after a long assistant turn. The prior turn would have been 1,426 WordPiece tokens for the 256-token encoder. The new turn windows had a maximum of 194 WordPiece tokens on that example, preserved message IDs and covered the tail. The standard development fixtures already stayed below the encoder limit before the change, so truncation did not explain their missing records.

BM25 now discounts common query scaffolding while keeping technical identifiers intact. Vector indexing covers oversized input in overlapping encoder-token windows and pools each item back to one normalized vector. Ranking considers up to three times the configured retrieval depth and still returns only the requested top K for source inspection. On the two development fixtures, testing K of 6, 12, and 24 and a more relevance-heavy weight profile tied on annotated recall after the packing changes. The default K of 12 and original weights were retained.

Packing puts mandatory controls first, then confirmed decisions and grounded user-reported implementation, unresolved problems, and verified resolutions. Background material competes for the remaining budget. Exact repeat detection keeps the category, status, case, and meaningful punctuation, replacing a similarity rule that could collapse two distinct technical statements. Compact mode uses shorter instructions. Auditable mode still includes evidence and decision history. All formats continue to be measured before export, and omitted mandatory records produce warnings.

## Paired offline results

Both grids completed all 420 evaluations. Figures below are means for compact hybrid across the same 20 conversations.

| Budget | Recall before → after | Precision before → after | Export tokens before → after | Preparation ms before → after |
| ---: | ---: | ---: | ---: | ---: |
| 500 | 53.33% → 100% | 95.25% → 100% | 394.40 → 371.85 | 153.45 → 131.85 |
| 1,000 | 55.83% → 100% | 76.67% → 95.71% | 772.15 → 751.95 | 60.60 → 69.20 |
| 2,000 | 68.33% → 100% | 79.83% → 85.71% | 1,364.70 → 1,485.20 | 111.33 → 99.25 |
| 4,000 | 77.50% → 100% | 81.91% → 85.71% | 1,949.30 → 2,443.60 | 193.07 → 182.45 |

Critical constraint retention and token-budget compliance stayed at 100%. The annotated stale-information and unsupported-record proxies stayed at zero. Raw chunk Recall@12 decreased from 20.83% to 19.17%. The final retention gain came from the broader candidate pool and from keeping verified facts once they reached packing. The 100% score covers the annotated facts in these synthetic conversations. Each case has a small set of explicit target facts, and higher budgets still admit extra material. It is not a general comprehension or factuality score.

For auditable hybrid, recall at 500 improved from 43.33% to 52.50%. Auditable recall reached 100% at 1,000 tokens and above on this corpus. Keeping evidence and historical decisions has a real cost at tight budgets.

## Live evaluation and optional synthesis

The capped live run preselected three synthetic conversations spanning development, interview preparation, and research. It targeted 500 tokens and reused persistent provider responses from the earlier pilot when prompts matched. Across the original and resumed invocations, Groq reported 19,971 tokens from 16 attempted requests. The report contains 12 completed rows, one failed row, and 107 unverified rows out of the 120-row single-budget grid. It identifies both quota-blocked work and the 17 cases intentionally outside this pilot. The research case stopped during full-conversation QA on HTTP 429. Failed Groq extraction or QA never yielded a counted offline row.

| Live case and method | Export tokens | Context recall | Constraint retention | Downstream QA |
| --- | ---: | ---: | ---: | ---: |
| Billing conventional summary | 357 | 83.33% | 100% | 83.33% |
| Billing optimized compact hybrid | 373 | 100% | 100% | 83.33% |
| SQL interview conventional summary | 237 | 50% | 0% | 33.33% |
| SQL interview optimized compact hybrid | 370 | 100% | 100% | 83.33% |

On billing, the only case paired with the previous live release, compact hybrid improved from 50% to 100% recall and from 33.33% to 83.33% QA accuracy. For both matched quality-pilot cases, compact hybrid used more receiving tokens than live conventional summarization. The sample is too small to establish live superiority.

Optional synthesis is off by default. It makes one logical provider request to choose an order for a bounded shortlist of grounded optional record IDs. Mandatory constraints, current decisions, and protected technical facts retain their deterministic priority. Provider text cannot become a context statement. Unknown, duplicate, excessive, or malformed IDs trigger the deterministic fallback. The UI reports the additional requests, latency and provider tokens separately from extraction.

On the archive development fixture at 500 tokens, the accepted Groq ordering used 1,251 reported provider tokens and 1,804 ms. Recall and constraint retention both stayed at 100%, and the export rose from 371 to 373 tokens. An initial malformed provider response fell back to deterministic packing. The experiment found no benefit for this fixture, so deployment defaults remain deterministic. [Synthesis probe](../datasets/reports/context-quality-synthesis.json)

## Reproduce and compare

```bash
backend/.venv/bin/python scripts/benchmark.py --split long-evaluation \
  --output /tmp/long-quality-offline
backend/.venv/bin/python scripts/benchmark.py --split long-evaluation --provider groq \
  --budgets 500 --case billing --case sql --case water \
  --max-requests 14 --max-provider-tokens 30000 --output /tmp/long-quality-groq
```

The row checkpoint distinguishes pipeline versions. Prompt-identical provider outputs remain reusable across versions. Compare the CSV and JSON reports in [the reports directory](../datasets/reports), or switch between measured report versions in Benchmark Lab.
