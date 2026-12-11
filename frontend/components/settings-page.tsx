"use client";

import { useState } from "react";
import { Save } from "lucide-react";
import type { BackendSettings, Preferences, Weights } from "@/lib/types";
import { Notice } from "./ui";

export function RetrievalControls({ value, change, rerank, maxTopK = 100, neural = true }: { value: Preferences; change: (value: Preferences) => void; rerank?: string | null; maxTopK?: number; neural?: boolean }) {
  return <>
    <label>Retrieval strategy<select value={value.strategy} onChange={(event) => change({ ...value, strategy: event.target.value as Preferences["strategy"] })}>
      <option value="bm25">BM25 · keyword search</option><option value="vector" disabled={!neural}>Vector · neural similarity</option>
      <option value="hybrid" disabled={!neural}>Hybrid · vector + BM25</option><option value="rerank" disabled={!rerank}>Hybrid + cross-encoder</option></select></label>
    <label>Chunking<select value={value.chunking} onChange={(event) => change({ ...value, chunking: event.target.value as Preferences["chunking"] })}>
      <option value="turn">Conversation turns</option><option value="fixed">Fixed tokens</option><option value="sliding">Sliding window</option></select></label>
    <div className="form-grid">
      {value.chunking !== "turn" && <label>Chunk tokens<input type="number" min={128} max={4096} value={value.chunk_size} onChange={(event) => change({ ...value, chunk_size: Number(event.target.value) })}/></label>}
      {value.chunking === "sliding" && <label>Overlap<input type="number" min={0} max={Math.min(2048, value.chunk_size - 1)} value={value.overlap} onChange={(event) => change({ ...value, overlap: Number(event.target.value) })}/></label>}
      <label>Top K<input type="number" min={1} max={maxTopK} value={value.top_k} onChange={(event) => change({ ...value, top_k: Number(event.target.value) })}/></label>
    </div>
    <details className="form-details"><summary>Ranking weights</summary><div className="form-grid">{(Object.keys(value.weights) as Array<keyof Weights>).map((name) =>
      <label key={name}>{name}<input type="number" min={0} max={1} step={0.01} value={value.weights[name]} onChange={(event) => change({ ...value, weights: { ...value.weights, [name]: Number(event.target.value) } })}/></label>)}</div></details>
  </>;
}

export function ProviderControls({ value, change, settings }: { value: Preferences; change: (value: Preferences) => void; settings?: BackendSettings }) {
  return <>
    <label>Extraction provider<select value={value.provider} onChange={(event) => change({ ...value, provider: event.target.value as Preferences["provider"], model: "" })}>
      <option value="offline">Local · deterministic extraction</option>{!settings?.demo && <option value="gemini">Gemini API</option>}<option value="groq">Groq API</option></select></label>
    {value.provider !== "offline" && <><label>Model identifier<input readOnly={settings?.demo} value={settings?.demo ? settings.providers[value.provider].model : value.model} placeholder={settings?.providers[value.provider].model || "Configure a compatible provider model"} onChange={(event) => change({ ...value, model: event.target.value })}/></label>
      {!settings?.providers[value.provider].key_configured && <small className="danger">{settings?.demo ? "Live extraction is unavailable. The demo will use local extraction." : "Set the provider key in the backend environment."}</small>}</>}
  </>;
}

export function SettingsPage({ preferences, settings, onSave }: { preferences: Preferences; settings?: BackendSettings; onSave: (value: Preferences) => void }) {
  const [value, setValue] = useState(preferences);
  return <>
    <div className="page-heading"><div><h1>Settings</h1><p>Set defaults for generation, privacy, and appearance.</p></div></div>
    <form className="form" onSubmit={(event) => { event.preventDefault(); onSave(value); }}>
      <div className="dashboard-grid">
        <section className="panel padded form"><h2>Models and privacy</h2><ProviderControls value={value} change={setValue} settings={settings}/>
          <label>Embedding model<input value={settings?.embedding_model ?? "BM25 only"} readOnly/></label>
          <small className="muted">Set RELAY_EMBEDDING_MODEL on the backend, then restart it to change models.</small>
          <label className="checkbox"><input type="checkbox" checked={value.redact} onChange={(event) => setValue({ ...value, redact: event.target.checked })}/> Redact sensitive information by default</label>
          <Notice>{settings?.demo ? "Groq receives transcript chunks only after you approve a live run. If Groq is unavailable or a quota is reached, the demo uses local extraction. Browser-based link importing is " + (settings.browser_import ? "enabled." : "disabled.") : "Gemini and Groq receive transcript chunks for extraction after you approve each run. Provider credentials stay on the backend."}</Notice></section>
        <section className="panel padded form"><h2>Retrieval and appearance</h2><RetrievalControls value={value} change={setValue} rerank={settings?.rerank_model} maxTopK={settings?.demo ? 24 : 100} neural={settings?.neural_retrieval}/>
          <label>Default token budget<input type="number" min={64} max={settings?.demo ? 8000 : 64000} value={value.budget} onChange={(event) => setValue({ ...value, budget: Number(event.target.value) })}/></label>
          <label>Theme<select value={value.theme} onChange={(event) => setValue({ ...value, theme: event.target.value as Preferences["theme"] })}><option value="light">Light</option><option value="dark">Dark</option></select></label>
        </section>
      </div>
      <div className="actions"><button className="button primary"><Save size={16}/> Save settings</button></div>
    </form>
  </>;
}
