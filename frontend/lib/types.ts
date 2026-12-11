export type Section = "workspace" | "import" | "generate" | "inspector" | "benchmarks" | "settings";
export type Provider = "offline" | "gemini" | "groq";
export type Strategy = "bm25" | "vector" | "hybrid" | "rerank";
export type Chunking = "turn" | "fixed" | "sliding";
export type AttachmentMetadata = { kind: string; name?: string; media_type?: string; size?: number };
export type Message = {
  id: string; role: string; content: string; order: number; parent: string | null;
  metadata?: { attachments?: AttachmentMetadata[] };
};
export type ShareDiagnostics = {
  fetch_method: "httpx" | "playwright"; parse_method: "json" | "dom" | "json+dom" | null;
  message_count: number; user_count: number; assistant_count: number; latency_ms: number;
  completeness: "complete" | "warning" | "unverified"; warnings: string[];
  failure_reason: string | null; fallback_reason: string | null;
};
export type Conversation = {
  id: string; title: string; created: string; message_count: number; original_tokens: number;
  import_diagnostics?: ShareDiagnostics;
  indexed: boolean; branches: string[]; documents: string[]; messages: Message[];
};
export type Fact = {
  id: string; category: string; statement: string; evidence: string; source_message_ids: string[];
  authority?: "user" | "assistant" | "other"; resolution_evidence?: Record<string, string>;
  status: string; verification: string; importance: number; order: number; mandatory: boolean; superseded_by: string | null;
};
export type Match = { id: string; text: string; sources: string[]; tokens: number; rank: number; bm25: number; cosine: number | null; rrf: number };
export type Metrics = { original_tokens: number; tokens: number; tokens_saved: number; compression: number; latency_ms: number; strategy: Strategy; provider: Provider; budget_ok: boolean; format_tokens: { md: number; txt: number; json: number } };
export type PackageSummary = { id: string; conversation_id: string; task: string; created: string; metrics: Metrics };
export type ExecutionDiagnostics = {
  requested_provider: Provider; executed_provider: Provider; executed_model: string | null;
  fallback_occurred: boolean; fallback_reason: string | null; llm_latency_ms: number;
  token_usage: Partial<Record<"input_tokens" | "output_tokens" | "total_tokens", number>> | null;
  retrieval_strategy: Strategy; requested_retrieval_strategy?: Strategy; retrieval_fallback_reason?: string; embedding_backend: string | null; cache_hit: boolean; request_count?: number;
  synthesis?: {
    applied: boolean; reason: string | null; latency_ms: number; request_count: number;
    token_usage: { total_tokens?: number } | null;
  };
};
export type ContextPackage = PackageSummary & {
  diagnostics?: ExecutionDiagnostics;
  preview: string; budget: number; warnings: string[]; selected: string[]; records: Fact[];
  excluded: string[]; matches: Match[]; scores: Record<string, number>;
};
export type Weights = { relevance: number; importance: number; recency: number; confirmation: number; verification: number };
export type Preferences = {
  provider: Provider; model: string; strategy: Strategy; chunking: Chunking; chunk_size: number;
  overlap: number; top_k: number; budget: number; redact: boolean; theme: "light" | "dark"; weights: Weights;
};
export type BackendSettings = {
  demo?: boolean; browser_import?: boolean; ephemeral_host?: boolean; neural_retrieval?: boolean;
  embedding_model: string | null; rerank_model: string | null; tokenizer: string;
  providers: Record<Exclude<Provider, "offline">, { key_configured: boolean; model: string }>;
};
export type EvaluationIssue = { case_id: string; method: string; budget: number | null; reason: string; stage?: string };
export type Benchmark = {
  id: string; mode: string; cases: number; budget: number; budgets?: number[];
  planned?: number; completed?: number; failures?: EvaluationIssue[]; remaining?: EvaluationIssue[];
  consumption?: { requests: number; estimated_input_tokens: number; reported_tokens: Record<string, number> | null };
  summary: Array<{ method: string; budget?: number | null } & Record<string, string | number | null | undefined>>;
  rows: Array<{ case_id: string; task: string; method: string; output?: string; budget?: number | null } &
    Record<string, string | number | null | undefined>>;
};
