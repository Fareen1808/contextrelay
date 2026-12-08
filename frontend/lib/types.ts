export type Section = "workspace" | "import" | "generate" | "inspector" | "benchmarks" | "settings";
export type Provider = "offline" | "gemini" | "groq";
export type Strategy = "bm25" | "vector" | "hybrid" | "rerank";
export type Chunking = "turn" | "fixed" | "sliding";
export type Message = { id: string; role: string; content: string; order: number; parent: string | null };
export type Conversation = {
  id: string; title: string; created: string; message_count: number; original_tokens: number;
  indexed: boolean; branches: string[]; documents: string[]; messages: Message[];
};
export type Fact = {
  id: string; category: string; statement: string; evidence: string; source_message_ids: string[];
  status: string; verification: string; importance: number; order: number; mandatory: boolean; superseded_by: string | null;
};
export type Match = { id: string; text: string; sources: string[]; tokens: number; rank: number; bm25: number; cosine: number | null; rrf: number };
export type Metrics = { original_tokens: number; tokens: number; tokens_saved: number; compression: number; latency_ms: number; strategy: Strategy; provider: Provider; budget_ok: boolean; format_tokens: { md: number; txt: number; json: number } };
export type PackageSummary = { id: string; conversation_id: string; task: string; created: string; metrics: Metrics };
export type ContextPackage = PackageSummary & {
  preview: string; budget: number; warnings: string[]; selected: string[]; records: Fact[];
  excluded: string[]; matches: Match[]; scores: Record<string, number>;
};
export type Weights = { relevance: number; importance: number; recency: number; confirmation: number; verification: number };
export type Preferences = {
  provider: Provider; model: string; strategy: Strategy; chunking: Chunking; chunk_size: number;
  overlap: number; top_k: number; budget: number; redact: boolean; theme: "light" | "dark"; weights: Weights;
};
export type BackendSettings = {
  embedding_model: string; rerank_model: string | null; tokenizer: string;
  providers: Record<Exclude<Provider, "offline">, { key_configured: boolean; model: string }>;
};
export type Benchmark = {
  id: string; mode: string; cases: number; budget: number;
  summary: Array<{ method: string } & Record<string, string | number | null>>;
  rows: Array<{ case_id: string; task: string; method: string; output: string } & Record<string, string | number | null>>;
};
