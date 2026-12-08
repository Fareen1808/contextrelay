import type { Preferences } from "./types";

export const defaults: Preferences = {
  provider: "offline", model: "", strategy: "bm25", chunking: "turn", chunk_size: 640,
  overlap: 80, top_k: 12, budget: 2000, redact: true, theme: "light",
  weights: { relevance: .65, importance: .2, recency: .05, confirmation: .06, verification: .04 },
};

export function fileKind(name: string) {
  const extension = name.split(".").at(-1)?.toLowerCase();
  if (extension === "json") return "json";
  if (extension === "txt" || extension === "md" || extension === "markdown") return "text";
  throw new Error("Choose a TXT, Markdown, or JSON file.");
}

export function displaysExternalConsent(provider: Preferences["provider"]) {
  return provider !== "offline";
}
