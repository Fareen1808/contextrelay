"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowDownToLine, Copy, GitBranch, Sparkles } from "lucide-react";
import { api, body, download } from "@/lib/api";
import { displaysExternalConsent } from "@/lib/preferences";
import type { BackendSettings, ContextPackage, Conversation, Fact, Message, PackageSummary, Preferences } from "@/lib/types";
import { ProviderControls, RetrievalControls } from "./settings-page";
import { Blank, Loading, Messages, Notice, errorText, percent } from "./ui";

const generation = z.object({
  conversation_id: z.string().min(1, "Choose a conversation"),
  task: z.string().trim().min(3, "Describe your next task").max(4000),
  budget: z.number().int().min(64).max(64000),
  consent: z.boolean(),
});
type Generation = z.infer<typeof generation>;

export function GeneratePage({ initialConversation, conversations, preferences, settings, onDone, notify }: {
  initialConversation?: string; conversations: Conversation[]; preferences: Preferences; settings?: BackendSettings; onDone: () => Promise<void>; notify: (text: string) => void;
}) {
  const { register, handleSubmit, control, setValue, formState: { errors } } = useForm<Generation>({
    resolver: zodResolver(generation),
    defaultValues: { conversation_id: conversations.find((item) => item.id === initialConversation)?.id ?? conversations[0]?.id ?? "", task: "", budget: preferences.budget, consent: false },
  });
  const conversationId = useWatch({ control, name: "conversation_id" });
  const selectedBudget = useWatch({ control, name: "budget" });
  const [config, setConfig] = useState(preferences);
  const [detailedProvenance, setDetailedProvenance] = useState(false);
  const [synthesis, setSynthesis] = useState(false);
  const canSynthesize = !settings?.demo && config.provider !== "offline" && !detailedProvenance;
  const [customBudget, setCustomBudget] = useState(![1000, 2000, 4000, 8000].includes(preferences.budget));
  const [messages, setMessages] = useState<Message[]>([]);
  const [result, setResult] = useState<ContextPackage>();
  const [sourceTab, setSourceTab] = useState<"original" | "matches">("original");
  const [active, setActive] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [format, setFormat] = useState<"md" | "json" | "txt">("md");

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    api<Conversation>("/conversations/" + conversationId).then((value) => {
      if (!cancelled) setMessages(value.messages);
    }).catch((reason) => { if (!cancelled) setError(errorText(reason)); });
    return () => { cancelled = true; };
  }, [conversationId]);

  function reveal(id: string) {
    setActive(id); setSourceTab("original");
    requestAnimationFrame(() => document.getElementById("source-" + id)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }

  async function submit(value: Generation) {
    if (displaysExternalConsent(config.provider) && !value.consent) { setError("Approve external processing before generating."); return; }
    setBusy(true); setError(""); setResult(undefined);
    try {
      const next = await api<ContextPackage>("/context/generate", body({
        conversation_id: value.conversation_id, budget: value.budget, task: value.task,
        options: {
          provider: config.provider, model: config.model, strategy: config.strategy, chunking: config.chunking,
          chunk_size: config.chunk_size, overlap: config.overlap, top_k: config.top_k, redact: config.redact,
          external_consent: value.consent, weights: config.weights, detailed_provenance: detailedProvenance,
          synthesis: canSynthesize && synthesis,
        },
      }));
      setResult(next); setSourceTab("matches"); notify("Context package generated"); await onDone();
    } catch (reason) { setError(errorText(reason)); }
    finally { setBusy(false); setValue("consent", false); }
  }

  async function copy() {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.preview);
      notify("Markdown copied");
    } catch (reason) { setError(errorText(reason)); }
  }

  return <>
    <div className="page-heading"><div><h1>Generate context</h1><p>Choose the next task and trace the resulting context to its original messages.</p></div></div>
    {settings?.ephemeral_host && <Notice>The free backend can take about a minute to wake. Conversations and packages disappear when it restarts. {settings.neural_retrieval ? "Hybrid retrieval can fall back to BM25." : "This demo uses BM25 keyword retrieval."} Download any results you want to keep.</Notice>}
    {settings?.demo && <Notice>This temporary demo starts with synthetic conversations. Avoid importing sensitive data. Live Groq extraction sends transcript chunks after you approve it and may fall back to local extraction.</Notice>}
    {error && <Notice error>{error}</Notice>}
    {!conversations.length ? <section className="panel"><Blank title="Import a conversation to get started"><Link href="/import" className="button primary">Import conversation</Link></Blank></section> :
      <div className="generation-grid">
        <details open className="panel collapsible"><summary>Generation settings</summary>
          <form className="form padded" onSubmit={handleSubmit(submit)}>
            <label>Conversation<select {...register("conversation_id", { onChange: () => { setMessages([]); setResult(undefined); setActive(""); } })} disabled={busy}>{conversations.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
            <label>Next task<textarea rows={5} placeholder="Continue implementing JWT authentication." {...register("task")}/>{errors.task && <small className="danger">{errors.task.message}</small>}</label>
            <label>Token budget<select value={customBudget ? "custom" : selectedBudget} onChange={(event) => {
              setCustomBudget(event.target.value === "custom");
              if (event.target.value !== "custom") setValue("budget", Number(event.target.value));
            }}>{[1000, 2000, 4000, 8000].map((budget) => <option key={budget} value={budget}>{budget.toLocaleString()} tokens</option>)}<option value="custom">Custom budget</option></select></label>
            {customBudget && <label>Custom token budget<input type="number" min={64} max={settings?.demo ? 8000 : 64000} {...register("budget", { valueAsNumber: true })}/>{errors.budget && <small className="danger">{errors.budget.message}</small>}</label>}
            <details className="form-details"><summary>Advanced configuration</summary><div className="form">
              <RetrievalControls value={config} change={setConfig} rerank={settings?.rerank_model} maxTopK={settings?.demo ? 24 : 100} neural={settings?.neural_retrieval}/><ProviderControls value={config} change={setConfig} settings={settings}/>
              <label className="checkbox"><input type="checkbox" checked={config.redact} onChange={(event) => setConfig({ ...config, redact: event.target.checked })}/> Redact detected sensitive text</label>
              <label className="checkbox"><input type="checkbox" checked={detailedProvenance} onChange={(event) => setDetailedProvenance(event.target.checked)}/> Include source quotes and decision history in export</label>
              {canSynthesize && <label className="checkbox"><input type="checkbox" checked={synthesis} onChange={(event) => setSynthesis(event.target.checked)}/> Reorder optional records with one additional LLM pass</label>}
            </div></details>
            {displaysExternalConsent(config.provider) && <label className="checkbox"><input type="checkbox" {...register("consent")}/> Send all readable messages in the selected branch to {config.provider} in chunks for this extraction.</label>}
            <button className="button primary" disabled={busy}><Sparkles size={16}/>{busy ? "Generating…" : "Generate context"}</button>
            <small className="muted">{config.provider === "offline" ? "Local deterministic extraction" : "External LLM extraction"} · {config.strategy.toUpperCase()}</small>
          </form>
        </details>
        <details open className="panel collapsible"><summary>Source evidence</summary>
          <div className="tabs panel-tabs"><button className={sourceTab === "original" ? "active" : ""} onClick={() => setSourceTab("original")}>Conversation</button><button className={sourceTab === "matches" ? "active" : ""} onClick={() => setSourceTab("matches")}>Retrieved</button></div>
          {sourceTab === "original" ? <Messages messages={messages} active={active} onSelect={reveal}/> : result?.matches.length ?
            <div className="message-list">{result.matches.map((match) => <article className="message" key={match.id}>
              <header><span className="badge positive">Rank {match.rank}</span><span className="muted">{match.tokens} tokens</span></header>
              <p className="muted">BM25 {match.bm25.toFixed(2)} · RRF {match.rrf.toFixed(4)}{match.cosine !== null && " · Cosine " + match.cosine.toFixed(3)}</p>
              <pre>{match.text}</pre><div className="actions">{match.sources.map((id) => <button key={id} className="text-button mono" onClick={() => reveal(id)}>{id}</button>)}</div>
            </article>)}</div> : <Blank title={result ? "No chunks matched this task" : "Run generation to see retrieved chunks"}/>}
        </details>
        <details open className="panel collapsible"><summary>Context package</summary>
          {busy ? <Loading label="Retrieving and verifying context"/> : result ? <div className="padded form">
            <div className="package-metrics"><span><strong>{result.metrics.tokens.toLocaleString()}</strong> / {result.budget.toLocaleString()} tokens</span><span className="badge">{result.metrics.compression < 0 ? percent(-result.metrics.compression) + " larger" : percent(result.metrics.compression) + " smaller"}</span></div>
            <small className="muted">{result.metrics.latency_ms} ms · {result.metrics.strategy.toUpperCase()} · cl100k_base estimate for other tokenizers</small>
            <small className="muted">{result.records.filter((record) => result.selected.includes(record.id) && record.verification === "supported").length} supported of {result.selected.length} exported records</small>
            {result.diagnostics && <RunDiagnostics diagnostics={result.diagnostics}/>}
            {result.warnings.map((warning) => <Notice key={warning}>{warning}</Notice>)}
            <pre className="package-preview">{result.preview}</pre>
            <div className="actions"><button className="button secondary" onClick={() => void copy()}><Copy size={15}/> Copy Markdown</button>
              <select aria-label="Export format" value={format} onChange={(event) => setFormat(event.target.value as typeof format)}><option value="md">Markdown</option><option value="json">JSON</option><option value="txt">Plain text</option></select>
              <button className="button primary" disabled={result.metrics.format_tokens[format] > result.budget} onClick={() => {
                void download("/context/" + result.id + "/export?format=" + format, "contextrelay." + format).catch((reason) => setError(errorText(reason)));
              }}><ArrowDownToLine size={15}/> Download</button></div>
            <Link href={"/inspector?package=" + result.id} className="text-button"><GitBranch size={16}/> Inspect, edit and exclude records</Link>
          </div> : <Blank title="Your context package will appear here"/>}
        </details>
      </div>}
  </>;
}

function RunDiagnostics({ diagnostics }: { diagnostics: NonNullable<ContextPackage["diagnostics"]> }) {
  const usage = diagnostics.token_usage;
  const value = (tokens?: number) => tokens === undefined ? "—" : tokens.toLocaleString();
  return <>
    {diagnostics.fallback_occurred && <Notice>Used offline extraction. {diagnostics.fallback_reason}</Notice>}
    <details className="form-details">
      <summary>Execution diagnostics</summary>
      <dl className="muted">
        <dt>Requested provider</dt><dd>{diagnostics.requested_provider}</dd>
        <dt>Executed provider</dt><dd>{diagnostics.executed_provider}</dd>
        <dt>Executed model</dt><dd>{diagnostics.executed_model ?? "None"}</dd>
        <dt>Fallback</dt><dd>{diagnostics.fallback_occurred ? "Yes" : "No"}</dd>
        <dt>LLM latency</dt><dd>{diagnostics.llm_latency_ms} ms</dd>
        <dt>LLM tokens (input / output / total)</dt><dd>{usage ? [usage.input_tokens, usage.output_tokens, usage.total_tokens].map(value).join(" / ") : "Unavailable"}</dd>
        <dt>Retrieval strategy</dt><dd>{diagnostics.retrieval_strategy.toUpperCase()}{diagnostics.retrieval_fallback_reason && " · " + diagnostics.retrieval_fallback_reason}</dd>
        <dt>Embedding backend</dt><dd>{diagnostics.embedding_backend ?? "None"}</dd>
        <dt>Extraction cache</dt><dd>{diagnostics.cache_hit ? "Hit" : "Miss"}</dd>
        {diagnostics.synthesis && <>
          <dt>Optional synthesis</dt><dd>{diagnostics.synthesis.applied ? "Applied" : diagnostics.synthesis.reason}</dd>
          <dt>Synthesis latency</dt><dd>{diagnostics.synthesis.latency_ms} ms</dd>
          <dt>Synthesis requests</dt><dd>{diagnostics.synthesis.request_count}</dd>
          <dt>Synthesis provider tokens</dt><dd>{diagnostics.synthesis.token_usage?.total_tokens ?? "Unavailable"}</dd>
        </>}
        {diagnostics.request_count !== undefined && <><dt>Provider requests</dt><dd>{diagnostics.request_count}</dd></>}
      </dl>
    </details>
  </>;
}

export function InspectorPage({ initialPackage, conversations, packages, notify }: { initialPackage?: string; conversations: Conversation[]; packages: PackageSummary[]; notify: (text: string) => void }) {
  const [id, setId] = useState(packages.find((item) => item.id === initialPackage)?.id ?? packages[0]?.id ?? "");
  const [conversationId, setConversationId] = useState(conversations[0]?.id ?? "");
  const [pkg, setPkg] = useState<ContextPackage>();
  const [records, setRecords] = useState<Fact[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [source, setSource] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [editId, setEditId] = useState("");
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [format, setFormat] = useState<"md" | "json" | "txt">("md");

  useEffect(() => {
    if (!id && !conversationId) return;
    let cancelled = false;
    const request = id
      ? Promise.all([api<ContextPackage>("/context/" + id), api<Message[]>("/context/" + id + "/sources")])
          .then(([value, originals]) => ({ value, originals, facts: value.records }))
      : Promise.all([api<Fact[]>("/conversations/" + conversationId + "/records"), api<Conversation>("/conversations/" + conversationId)])
          .then(([facts, conversation]) => ({ value: undefined, originals: conversation.messages, facts }));
    request.then(({ value, originals, facts }) => {
      if (cancelled) return;
      setPkg(value); setRecords(facts); setMessages(originals);
    }).catch((reason) => { if (!cancelled) setError(errorText(reason)); }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [id, conversationId]);

  function resetRecordView() {
    setLoading(true); setError(""); setSource(""); setEditId(""); setCategory(""); setStatus("");
  }

  async function edit(record: Fact, change: { statement?: string; exclude?: boolean }) {
    if (!id) return;
    setBusy(true); setError("");
    try {
      const next = await api<ContextPackage>("/context/" + id, body({ record_id: record.id, ...change }, "PATCH"));
      setPkg(next); setRecords(next.records); setEditId(""); notify("Context package updated");
    } catch (reason) { setError(errorText(reason)); }
    finally { setBusy(false); }
  }

  const categories = [...new Set(records.map((record) => record.category))].sort();
  const statuses = [...new Set(records.map((record) => record.status))].sort();
  const filtered = records.filter((record) => (!category || category === record.category) && (!status || status === record.status)
    && (record.statement + " " + record.evidence).toLowerCase().includes(query.toLowerCase()));
  const timeline = records.filter((record) => ["decision", "stack", "rejected"].includes(record.category)
    || ["conflicting", "superseded"].includes(record.status));
  return <>
    <div className="page-heading"><div><h1>Context inspector</h1><p>Review extracted facts, decision history, and source evidence.</p></div></div>
    {error && <Notice error>{error}</Notice>}
    {!conversations.length ? <section className="panel"><Blank title="No conversations to inspect"><Link href="/import" className="button primary">Import conversation</Link></Blank></section> : <>
      <div className="panel padded filter-grid">
        <label>Package<select value={id} onChange={(event) => { if (event.target.value !== id) { resetRecordView(); setId(event.target.value); } }}>
          <option value="">Conversation records</option>{packages.map((item) => <option key={item.id} value={item.id}>{item.task}</option>)}</select></label>
        {!id && <label>Conversation<select value={conversationId} onChange={(event) => { if (event.target.value !== conversationId) { resetRecordView(); setConversationId(event.target.value); } }}>
          {conversations.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>}
        <label>Search<input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search statements or evidence"/></label>
        <label>Category<select value={category} onChange={(event) => setCategory(event.target.value)}><option value="">All categories</option>{categories.map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option>{statuses.map((name) => <option key={name}>{name}</option>)}</select></label>
      </div>
      {loading ? <Loading label="Loading context records"/> : <div className="inspector-grid">
        <section className="panel"><div className="panel-title"><h2>Context records</h2><span className="badge">{filtered.length} records</span></div>
          {!filtered.length && <Blank title="No matching records"/>}
          {categories.map((name) => {
            const group = filtered.filter((record) => record.category === name);
            if (!group.length) return null;
            return <div key={name} className="record-group"><h3>{name.replace("_", " ")}</h3>{group.map((record) => {
              const excluded = pkg?.excluded.includes(record.id);
              return <article className="record" key={record.id}>
                <div className="actions"><span className={"badge " + (record.status === "confirmed" ? "positive" : "")}>{record.status}</span><span className="badge">{record.verification}</span><span className="muted">Importance {record.importance.toFixed(2)}</span>{record.mandatory && <span className="badge">Mandatory</span>}
                  {pkg && <><span className="muted">Ranking {pkg.scores[record.id]?.toFixed(3) ?? "—"}</span><span className="badge">{excluded ? "Excluded" : pkg.selected.includes(record.id) ? "In export" : "Outside export"}</span></>}</div>
                {editId === record.id ? <div className="form"><textarea aria-label="Edit statement" value={draft} onChange={(event) => setDraft(event.target.value)} rows={4}/><div className="actions"><button className="button primary" disabled={busy || !draft.trim()} onClick={() => void edit(record, { statement: draft.trim() })}>Save edit</button><button className="button secondary" onClick={() => setEditId("")}>Cancel</button></div></div> : <pre>{record.statement}</pre>}
                <blockquote>{record.evidence}</blockquote>
                {Object.entries(record.resolution_evidence ?? {}).map(([sourceId, quote]) =>
                  <blockquote key={sourceId}>{quote}</blockquote>)}
                <div className="actions">{record.source_message_ids.map((key) => <button className="text-button mono" key={key} onClick={() => setSource(key)}>{key}</button>)}
                  {pkg && <><button className="text-button" disabled={busy} onClick={() => { setDraft(record.statement); setEditId(record.id); }}>Edit</button>
                    {pkg.selected.includes(record.id) && <button className="text-button" disabled={busy} onClick={() => void edit(record, { exclude: !excluded })}>{excluded ? "Restore" : "Exclude"}</button>}</>}</div>
              </article>;
            })}</div>;
          })}
        </section>
        <div className="form">
          <section className="panel"><div className="panel-title"><h2>Original source</h2></div>{source ? <Messages messages={messages.filter((message) => message.id === source)} active={source}/> : <Blank title="Select a source reference"/>}</section>
          <section className="panel"><div className="panel-title"><h2>Decision timeline</h2><GitBranch size={17}/></div>
            {timeline.length ? timeline.map((record) => <div key={record.id} className="row"><div><strong>{record.statement}</strong><p>{record.status}{record.superseded_by && " · replaced by " + record.superseded_by}</p></div><button className="text-button mono" onClick={() => setSource(record.source_message_ids[0])}>{record.source_message_ids[0]}</button></div>) : <Blank title="No decision history"/>}</section>
          {pkg && <section className="panel padded form"><h2>Updated export</h2>{!pkg.metrics.budget_ok && <Notice>The edited package exceeds the budget in at least one format. Shorten it or exclude a record before exporting that format.</Notice>}<pre className="package-preview">{pkg.preview}</pre><div className="actions">
            <select aria-label="Updated export format" value={format} onChange={(event) => setFormat(event.target.value as typeof format)}><option value="md">Markdown</option><option value="json">JSON</option><option value="txt">Plain text</option></select>
            <button className="button primary" disabled={pkg.metrics.format_tokens[format] > pkg.budget} onClick={() => void download("/context/" + pkg.id + "/export?format=" + format, "contextrelay." + format).catch((reason) => setError(errorText(reason)))}>Download</button>
          </div></section>}
        </div>
      </div>}
    </>}
  </>;
}
