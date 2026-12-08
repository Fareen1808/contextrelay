"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownToLine, FlaskConical } from "lucide-react";
import { api, body, download } from "@/lib/api";
import type { BackendSettings, Benchmark, Provider, Strategy } from "@/lib/types";
import { Blank, Loading, Notice, errorText } from "./ui";

const metrics = [
  ["context_recall", "Context recall", "%"], ["context_precision", "Context precision", "%"],
  ["constraint_retention", "Constraint retention", "%"], ["decision_retention", "Decision retention", "%"],
  ["tokens", "Token consumption", ""], ["token_reduction", "Token reduction", "%"], ["budget_compliance", "Budget compliance", "%"],
  ["unsupported_claim_rate", "Unsupported claim proxy", "%"], ["stale_rate", "Stale information rate", "%"],
  ["latency_ms", "Processing latency", "ms"], ["retrieval_recall", "Retrieval Recall@K", "%"], ["qa_accuracy", "Downstream QA accuracy", "%"],
] as const;
const methodNames: Record<string, string> = { "Full conversation": "Full", "Conventional summary": "Summary", ContextRelay: "ContextRelay" };

export function BenchmarkPage({ settings }: { settings?: BackendSettings }) {
  const [result, setResult] = useState<Benchmark>();
  const [provider, setProvider] = useState<Provider>("offline");
  const [strategy, setStrategy] = useState<Exclude<Strategy, "rerank">>("bm25");
  const [budget, setBudget] = useState(1000);
  const [split, setSplit] = useState("evaluation");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [caseId, setCaseId] = useState("");

  async function run() {
    setBusy(true); setError("");
    try {
      const value = await api<Benchmark>("/evaluation/run", body({ budget, split, provider, strategy, external_consent: consent }));
      setResult(value); setCaseId(value.rows[0]?.case_id ?? "");
    } catch (reason) { setError(errorText(reason)); }
    finally { setBusy(false); }
  }

  return <>
    <div className="page-heading"><div><h1>Benchmark lab</h1><p>Measure retrieval and context retention against two baselines on annotated synthetic conversations.</p></div></div>
    {error && <Notice error>{error}</Notice>}
    <form className="panel padded form" onSubmit={(event) => { event.preventDefault(); void run(); }}>
      <div className="filter-grid">
        <label>Dataset<select value={split} onChange={(event) => setSplit(event.target.value)}><option value="evaluation">Held-out evaluation</option><option value="development">Development fixture</option></select></label>
        <label>Evaluation mode<select value={provider} onChange={(event) => { setProvider(event.target.value as Provider); setConsent(false); }}><option value="offline">Offline extractive</option>
          <option value="gemini" disabled={!settings?.providers.gemini.key_configured || !settings?.providers.gemini.model}>Live Gemini</option>
          <option value="groq" disabled={!settings?.providers.groq.key_configured || !settings?.providers.groq.model}>Live Groq</option></select></label>
        <label>Retrieval<select value={strategy} onChange={(event) => setStrategy(event.target.value as typeof strategy)}><option value="bm25">BM25</option><option value="vector">Vector</option><option value="hybrid">Hybrid</option></select></label>
        <label>Token budget<input type="number" min={128} max={8000} value={budget} onChange={(event) => setBudget(Number(event.target.value))}/></label>
      </div>
      {provider !== "offline" && <label className="checkbox"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)}/> Send synthetic benchmark data to {provider}</label>}
      <div className="actions"><button className="button primary" disabled={busy || (provider !== "offline" && !consent)}><FlaskConical size={16}/> Run evaluation</button>
        {result && ["json", "csv"].map((format) => <button type="button" className="button secondary" key={format} onClick={() => {
          void download("/evaluation/" + result.id + "/export?format=" + format, "contextrelay-evaluation." + format).catch((reason) => setError(errorText(reason)));
        }}><ArrowDownToLine size={15}/>{format.toUpperCase()}</button>)}</div>
    </form>
    {busy && <Loading label="Running benchmark cases"/>}
    {result ? <>
      <div className="section-heading"><h2>{result.mode} results</h2><p>{result.cases} cases · {result.budget} token budget. Rates use fixture annotations. Downstream QA requires a live receiving model.</p></div>
      <div className="chart-grid">{metrics.map(([key, title, unit]) => {
        const points = result.summary.filter((row) => row[key] != null).map((row) => ({
          method: methodNames[row.method], value: Number(row[key]) * (unit === "%" ? 100 : 1),
        }));
        return <article className="panel padded chart-card" key={key}><h3>{title}</h3>{points.length ? <ResponsiveContainer width="100%" height={155}>
          <BarChart data={points} margin={{ left: -20, right: 6, top: 8 }}><CartesianGrid vertical={false} stroke="var(--line)"/>
            <XAxis dataKey="method" tick={{ fontSize: 11, fill: "var(--muted)" }}/><YAxis tick={{ fontSize: 11, fill: "var(--muted)" }}/>
            <Tooltip formatter={(value) => Number(value).toFixed(2) + unit}/><Bar dataKey="value" fill="var(--chart)" radius={[4, 4, 0, 0]}/></BarChart>
        </ResponsiveContainer> : <p className="muted">Unavailable for this run.</p>}</article>;
      })}</div>
      <section className="panel padded form"><label>Inspect a case<select value={caseId} onChange={(event) => setCaseId(event.target.value)}>
        {[...new Set(result.rows.map((row) => row.case_id))].map((id) => <option key={id}>{id}</option>)}</select></label>
        {result.rows.filter((row) => row.case_id === caseId).map((row) => <details className="form-details" key={row.method}><summary>{row.method} · {row.tokens} tokens</summary>
          <p>{row.task}</p><p className="muted">Recall {Math.round(Number(row.context_recall) * 100)}% · Precision {Math.round(Number(row.context_precision) * 100)}% · {row.latency_ms} ms</p><pre className="package-preview">{row.output}</pre></details>)}</section>
    </> : !busy && <section className="panel"><Blank title="Run an evaluation to see measured results"/></section>}
  </>;
}
