"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownToLine, FlaskConical } from "lucide-react";
import { api, body, download } from "@/lib/api";
import type { BackendSettings, Benchmark, Provider } from "@/lib/types";
import { Blank, Loading, Notice, errorText } from "./ui";

const metrics = [
  ["context_recall", "Context recall", "%"], ["context_precision", "Context precision", "%"],
  ["constraint_retention", "Constraint retention", "%"], ["decision_retention", "Decision retention", "%"],
  ["rejected_accuracy", "Rejected proposal detection", "%"],
  ["tokens", "Token consumption", ""], ["token_reduction", "Token reduction", "%"], ["budget_compliance", "Budget compliance", "%"],
  ["unsupported_claim_rate", "Unsupported claim proxy", "%"], ["stale_rate", "Stale information rate", "%"],
  ["latency_ms", "Processing latency", "ms"], ["retrieval_recall", "Retrieval Recall@K", "%"], ["qa_accuracy", "Downstream QA accuracy", "%"],
] as const;
const methodNames: Record<string, string> = {
  "Full conversation": "Full", "Conventional summary": "Summary", ContextRelay: "ContextRelay",
  "Hybrid compact": "Compact", "Hybrid auditable": "Auditable", Vector: "Vector", BM25: "BM25",
};
const trendColors = ["#7254a0", "#325f84", "#746326", "#b5536e", "#318074"];

export function BenchmarkPage({ settings }: { settings?: BackendSettings }) {
  const [result, setResult] = useState<Benchmark>();
  const [provider, setProvider] = useState<Provider>("offline");
  const [budget, setBudget] = useState(1000);
  const [split, setSplit] = useState("long-evaluation");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [caseId, setCaseId] = useState("");
  const [reportVersion, setReportVersion] = useState<"quality" | "baseline">("quality");
  const demo = settings?.demo;
  const configured = provider === "offline" ||
    !!(settings?.providers[provider]?.key_configured && settings.providers[provider].model);

  async function run(measured = false) {
    if (demo && !measured) return;
    setBusy(true); setError("");
    try {
      const value = measured
        ? await api<Benchmark>("/evaluation/long-" + (reportVersion === "quality" ? "quality-" : "") + provider)
        : await api<Benchmark>("/evaluation/run", body({ split, provider, external_consent: consent }));
      setResult(value);
      setCaseId(value.rows[0]?.case_id ?? value.failures?.[0]?.case_id ?? "");
      setBudget(value.budgets?.includes(1000) ? 1000 : value.budget);
    } catch (reason) { setError(errorText(reason)); }
    finally { setBusy(false); }
  }

  const trendMethods = [...new Set(result?.summary.filter((row) => row.budget != null).map((row) => row.method))];
  const trend = result?.budgets?.map((target) => ({
    budget: target,
    ...Object.fromEntries(result.summary.filter((row) => row.budget === target)
      .map((row) => [row.method, Number(row.context_recall) * 100])),
  }));
  const caseIds = [...new Set([...(result?.rows.map((row) => row.case_id) ?? []),
    ...(result?.failures?.map((row) => row.case_id) ?? []), ...(result?.remaining?.map((row) => row.case_id) ?? [])])];

  return <>
    <div className="page-heading"><div><h1>Benchmark lab</h1><p>Compare retention and receiving-model token use across annotated long conversations.</p></div></div>
    {error && <Notice error>{error}</Notice>}
    <form className="panel padded form" onSubmit={(event) => { event.preventDefault(); void run(); }}>
      <div className="filter-grid">
        {!demo && <label>Dataset<select value={split} onChange={(event) => setSplit(event.target.value)}><option value="long-evaluation">Long held-out evaluation</option><option value="long-development">Long development fixtures</option></select></label>}
        <label>Evaluation mode<select value={provider} onChange={(event) => { setProvider(event.target.value as Provider); setConsent(false); }}><option value="offline">Offline extractive</option>
          {!demo && <option value="gemini">Live Gemini</option>}<option value="groq">Live Groq</option></select></label>
        {split === "long-evaluation" && provider !== "gemini" && <label>Measured report<select aria-label="Measured report" value={reportVersion}
          onChange={(event) => setReportVersion(event.target.value as typeof reportVersion)}>
          <option value="quality">Quality optimization</option><option value="baseline">Previous benchmark</option>
        </select></label>}
      </div>
      {demo && <Notice>Public visitors can view and download measured results. Benchmark execution is available in the private workspace.</Notice>}
      {!demo && !configured && <small className="muted">Configure this provider to run a new live evaluation.</small>}
      {!demo && provider !== "offline" && configured && <label className="checkbox"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)}/> Send synthetic benchmark data to {provider}</label>}
      <div className="actions">{!demo && <button className="button primary" disabled={busy || !configured || (provider !== "offline" && !consent)}><FlaskConical size={16}/> Run or resume evaluation</button>}
        {split === "long-evaluation" && provider !== "gemini" && <button type="button" className="button secondary" disabled={busy} onClick={() => void run(true)}>Load measured report</button>}
        {result && ["json", "csv"].map((format) => <button type="button" className="button secondary" key={format} onClick={() => {
          void download("/evaluation/" + result.id + "/export?format=" + format, "contextrelay-evaluation." + format).catch((reason) => setError(errorText(reason)));
        }}><ArrowDownToLine size={15}/>{format.toUpperCase()}</button>)}</div>
    </form>
    {busy && <Loading label={demo ? "Loading measured report" : "Loading benchmark results"}/>}
    {result ? <>
      <div className="section-heading"><h2>{result.mode} results</h2><p>{result.cases} cases · {result.completed ?? result.rows.length} completed of {result.planned ?? result.rows.length} evaluations. Downstream QA requires a live receiving model.</p></div>
      {result.consumption && <p className="muted">This execution used {result.consumption.requests} provider requests, {result.consumption.estimated_input_tokens.toLocaleString()} estimated input tokens and {result.consumption.reported_tokens?.total_tokens?.toLocaleString() ?? "unavailable"} provider-reported total tokens.</p>}
      {!!result.remaining?.length && <Notice>{result.remaining.length} evaluations remain unverified. Select a case to inspect pending or failed methods.</Notice>}
      {trend && trendMethods.length > 0 && <article className="panel padded chart-card"><h3>Context recall by token budget</h3>
        <ResponsiveContainer width="100%" height={220}><LineChart data={trend}>
          <CartesianGrid stroke="var(--line)"/><XAxis dataKey="budget"/><YAxis domain={[0, 100]}/>
          <Tooltip formatter={(value) => Number(value).toFixed(1) + "%"}/>
          {trendMethods.map((method, i) => <Line key={method} dataKey={method} stroke={trendColors[i % trendColors.length]}/>)}
        </LineChart></ResponsiveContainer>
      </article>}
      {result.budgets && <label>Chart budget<select value={budget} onChange={(event) => setBudget(Number(event.target.value))}>
        {result.budgets.map((target) => <option key={target} value={target}>{target} tokens</option>)}
      </select></label>}
      <div className="chart-grid">{metrics.map(([key, title, unit]) => {
        const points = result.summary.filter((row) => row[key] != null && (row.budget == null || row.budget === budget)).map((row) => ({
          method: methodNames[row.method] ?? row.method, value: Number(row[key]) * (unit === "%" ? 100 : 1),
        }));
        return <article className="panel padded chart-card" key={key}><h3>{title}</h3>{points.length ? <ResponsiveContainer width="100%" height={155}>
          <BarChart data={points} margin={{ left: -20, right: 6, top: 8 }}><CartesianGrid vertical={false} stroke="var(--line)"/>
            <XAxis dataKey="method" tick={{ fontSize: 11, fill: "var(--muted)" }}/><YAxis tick={{ fontSize: 11, fill: "var(--muted)" }}/>
            <Tooltip formatter={(value) => Number(value).toFixed(2) + unit}/><Bar dataKey="value" fill="var(--chart)" radius={[4, 4, 0, 0]}/></BarChart>
        </ResponsiveContainer> : <p className="muted">Unavailable for this run.</p>}</article>;
      })}</div>
      <section className="panel padded form"><label>Inspect a case<select value={caseId} onChange={(event) => setCaseId(event.target.value)}>
        {caseIds.map((id) => <option key={id}>{id}</option>)}</select></label>
        {result.rows.filter((row) => row.case_id === caseId).map((row) => <details className="form-details" key={row.method + (row.budget ?? "")}><summary>{row.method}{row.budget ? " · " + row.budget + " budget" : ""} · {row.tokens} tokens</summary>
          <p>{row.task}</p><p className="muted">Recall {Math.round(Number(row.context_recall) * 100)}% · Precision {Math.round(Number(row.context_precision) * 100)}% · {row.latency_ms} ms</p>{row.output && <pre className="package-preview">{row.output}</pre>}</details>)}
        {[...(result.failures ?? []), ...(result.remaining ?? [])].filter((row) => row.case_id === caseId).map((row) =>
          <p className="muted" key={row.method + (row.budget ?? "")}>{row.method} {row.budget ?? ""} · {row.stage ?? "Pending"} · {row.reason}</p>)}
      </section>
    </> : !busy && <section className="panel"><Blank title="Run an evaluation to see measured results"/></section>}
  </>;
}
