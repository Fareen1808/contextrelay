# ContextRelay interview guide

## Two-minute walkthrough

AI conversations hold decisions, constraints, code references and TODOs that are difficult to carry forward when you change assistants. ContextRelay imports those transcripts and preserves the selected branch. A user describes the next task and chooses a token budget. The backend finds relevant turns and statements with BM25, local neural vectors, or both. It uses speaker and evidence checks to classify confirmed decisions, keeps explicit corrections in a decision history, and assembles a portable Markdown, JSON or text package. A local benchmark compares annotated retention, staleness and token cost against two baselines. On short fixtures, labeled evidence can make ContextRelay packages larger than either baseline.

A request moves from the Next.js form to FastAPI, loads conversation rows from SQLite, prepares candidate records, and retrieves chunks and records. Ranking includes recency and confirmation. The renderer measures the actual exported text before serving it. The user can edit statements, check source messages and remove records before download. Optional Gemini and Groq calls are bounded, require consent and return schema-validated candidates.

## Technical questions

| # | Question | Answer |
| --- | --- | --- |
| 1 | Why normalize imports? | One message schema lets extraction and retrieval share IDs, order, roles and source text. |
| 2 | How are ChatGPT branches isolated? | Follow the chosen leaf's parents and reverse the chain. Cycles or broken links fail validation. |
| 3 | Where does message order come from? | Import path order supplies the canonical ordinal. Timestamps remain optional metadata. |
| 4 | How do pasted code blocks keep role labels? | The parser tracks fence delimiters and ignores role markers within the fence. |
| 5 | What happens when JSON is malformed? | Parsing fails before persistence and returns a 422 response. |
| 6 | Why chunk by conversation turn? | A retrieval hit can preserve both a question and its response. |
| 7 | When is fixed chunking useful? | A fixed token span is a baseline with consistent boundaries. It can split code or turns. |
| 8 | What does overlap buy? | Evidence near a boundary appears in adjacent windows, at a cost in duplicate content. |
| 9 | How are chunk citations preserved? | Chunks store source IDs from message spans or the conversation turn. |
| 10 | Why extract atomic statements? | Individual facts can be verified, ranked, edited and excluded independently. |
| 11 | How are provider outputs validated? | Pydantic checks the JSON shape, enum fields, citation list and importance range. |
| 12 | Why retry invalid extraction? | A second bounded request can recover malformed output or a transient error. |
| 13 | How are secrets configured? | Provider keys live in backend environment variables and only key presence is exposed. |
| 14 | What is the default extraction mode? | Deterministic local rules. Neural retrieval and external extraction are separate options. |
| 15 | How do vectors get created? | A pretrained Sentence Transformers model encodes text into normalized float vectors. |
| 16 | Why use cosine similarity? | It compares unit-vector direction and supports semantic matches across different words. |
| 17 | Why FAISS IndexFlatIP? | Exact normalized inner products make a suitable baseline at conversation scale. |
| 18 | How are stale index entries avoided? | Filenames depend on model and the complete ordered indexed text set. |
| 19 | How does the system filter by conversation? | Each conversation supplies its own corpus and namespaced FAISS directory. |
| 20 | How is keyword search protected against tiny-corpus IDF behavior? | Nonpositive IDF values are recalculated using smoothed document frequency. |
| 21 | Why use RRF? | It fuses ranks without comparing BM25 magnitudes directly with cosine. |
| 22 | What is the optional reranker? | A configured cross-encoder scores the fused union with query and passage together. |
| 23 | Why rank both chunks and records? | Records give precise facts. Chunks preserve surrounding context and source recall. |
| 24 | What contributes to a record's score? | Direct retrieval rank, supporting turn rank, importance, recency, confirmation and verification. |
| 25 | How are global constraints protected? | Supported user requirements and constraints qualify as mandatory regardless of retrieval rank. |
| 26 | How does the system recognize a correction? | It checks related versions, topics and lexical or semantic evidence for explicit correction language. |
| 27 | Can assistant proposals overwrite decisions? | Only supported user statements can resolve earlier confirmed decisions. |
| 28 | How are unresolved version conflicts represented? | Both records receive conflicting status and can appear under open questions. |
| 29 | Is implementation progress automatically confirmed? | Assistant claims remain unverified unless independently confirmed within the transcript. |
| 30 | What does evidence verification check? | Evidence must occur in a cited message and must cover claimed filenames, paths and numeric values. |
| 31 | How are near-duplicate decisions handled? | Exact text deduplication and optional cosine deduplication preserve status and category boundaries. |
| 32 | What does the exporter count? | The complete text of each format, including headings, citations and receiving instructions. |
| 33 | Why can token estimates differ across models? | The project uses cl100k_base and receiving assistants may apply other tokenizers. |
| 34 | What if mandatory records exceed the budget? | The preview lists omitted mandatory record IDs and asks for a larger budget. |
| 35 | What happens when a record edit introduces a claim? | The API revalidates the statement and excludes it if its evidence does not support it. |
| 36 | How is prompt injection contained? | Conversation text remains in the data payload, instructions remain separate, and the provider has no tools. |
| 37 | How does deletion cascade? | SQLite foreign keys delete dependent packages and the service clears associated FAISS files. |
| 38 | Why SQLite? | It removes an infrastructure dependency for a local single-user workflow. |
| 39 | Which benchmark outputs are reproducible? | Fixture annotations, method outputs and deterministic scores. Runtime latency varies by host and warmup. |
| 40 | How are baselines handled offline? | Full history is passed through. The conventional summary extracts first sentences under the same approximate budget. |
| 41 | How is downstream accuracy measured? | Live mode asks one receiving model the same questions for every method and scores annotated literal answers. |
| 42 | How should developers read unsupported claim metrics? | They are annotation and evidence proxies and use different observable information for structured and plain outputs. |
| 43 | How would you improve ranking? | Evaluate longer transcripts with separately authored tasks and tune weights on the development split. |
| 44 | When would you add a background queue? | When long runs need cancellation, concurrency, retries and resumable progress independent of HTTP. |
| 45 | What are alternatives to greedy allocation? | Knapsack optimization or constrained planning can account for section overhead and utility together. |
| 46 | How would you improve verification? | Add calibrated entailment and numerical checks and report false positives against human labels. |

## Limitations and future work

Implicit topic changes, multimodal transcript attachments, and reasoning about external project state require richer evidence. Benchmark fixtures cover five domains but share a synthetic construction pattern. An expanded evaluation would add independently written long histories, cross-model question answering and human review.
