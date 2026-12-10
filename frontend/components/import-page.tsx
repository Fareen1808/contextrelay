"use client";

import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowRight, FileUp, FlaskConical } from "lucide-react";
import { ApiError, api, body } from "@/lib/api";
import { fileKind } from "@/lib/preferences";
import type { Conversation, Preferences, ShareDiagnostics } from "@/lib/types";
import { Blank, Loading, Messages, Notice, errorText } from "./ui";

const schema = z.object({
  title: z.string().trim().min(1).max(160), text: z.string().min(1, "Paste or upload a conversation").max(2_000_000),
  kind: z.enum(["text", "json"]), document: z.number(), branch: z.string().nullable(), redact: z.boolean(),
});
type Input = z.infer<typeof schema>;

export function ImportPage({ preferences, onDone, notify }: { preferences: Preferences; onDone: () => Promise<void>; notify: (text: string) => void }) {
  const [tab, setTab] = useState<"paste" | "file" | "link">("paste");
  const [preview, setPreview] = useState<Conversation>();
  const [shareUrl, setShareUrl] = useState("");
  const [shareRedact, setShareRedact] = useState(preferences.redact);
  const [shareDigest, setShareDigest] = useState("");
  const [shareDiagnostics, setShareDiagnostics] = useState<ShareDiagnostics>();
  const [imported, setImported] = useState<Conversation>();
  const [fileName, setFileName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset, getValues, setValue, formState: { errors } } = useForm<Input>({
    resolver: zodResolver(schema),
    defaultValues: { title: "Imported conversation", text: "", kind: "text", document: 0, branch: null, redact: preferences.redact },
  });

  async function process(value: Input, previewOnly: boolean) {
    setBusy(true); setError(""); setImported(undefined);
    try {
      const result = await api<Conversation>("/conversations/import", body({ ...value, preview: previewOnly }));
      setPreview(result);
      if (!previewOnly) { setImported(result); notify("Conversation imported"); await onDone(); }
    } catch (reason) { setError(errorText(reason)); setPreview(undefined); }
    finally { setBusy(false); }
  }

  function selectTab(next: typeof tab) {
    setTab(next);
    setPreview(undefined);
    setImported(undefined);
    setError("");
    setShareDigest("");
    setShareDiagnostics(undefined);
  }

  async function fetchLink(previewOnly: boolean) {
    setBusy(true); setError(""); setImported(undefined); setShareDiagnostics(undefined);
    try {
      const result = await api<Conversation & { preview_digest?: string }>("/conversations/import-link", body({
        url: shareUrl.trim(), redact: shareRedact, preview: previewOnly,
        preview_digest: previewOnly ? undefined : shareDigest,
      }));
      setPreview(result);
      setShareDigest(result.preview_digest ?? "");
      setShareDiagnostics(result.import_diagnostics);
      if (!previewOnly) { setImported(result); notify("Conversation imported"); await onDone(); }
    } catch (reason) {
      setError(errorText(reason)); setPreview(undefined); setShareDigest("");
      if (reason instanceof ApiError && reason.detail && typeof reason.detail === "object" && "diagnostics" in reason.detail) {
        setShareDiagnostics(reason.detail.diagnostics as ShareDiagnostics);
      }
    } finally { setBusy(false); }
  }

  async function loadFile(file?: File) {
    if (!file) return;
    try {
      const kind = fileKind(file.name);
      if (file.size > 2_000_000) throw new Error("Choose a file smaller than 2 MB.");
      const value: Input = { ...getValues(), kind, text: await file.text(), title: file.name.slice(0, 160), branch: null, document: 0 };
      reset(value); setFileName(file.name); await process(value, true);
    } catch (reason) { setError(errorText(reason)); setPreview(undefined); }
  }

  async function sample() {
    try {
      const item = await api<{ title: string; text: string }>("/sample");
      const value: Input = { ...getValues(), ...item, kind: "text", document: 0, branch: null };
      selectTab("paste"); reset(value); await process(value, true);
    } catch (reason) { setError(errorText(reason)); }
  }

  const changeDocument = (document: number, branch: string | null) => {
    const value = { ...getValues(), document, branch };
    setValue("document", document); setValue("branch", branch);
    void process(value, true);
  };

  return <>
    <div className="page-heading"><div><h1>Import conversation</h1><p>Preview the messages and choose a branch before saving.</p></div><button className="button secondary" onClick={() => void sample()} disabled={busy}><FlaskConical size={16}/> Try a sample</button></div>
    {error && <Notice error>{error}</Notice>}
    {imported && <Notice>Imported {imported.message_count} messages. <Link className="text-button" href={"/generate?conversation=" + imported.id}>Generate context <ArrowRight size={14}/></Link></Notice>}
    <div className="dashboard-grid">
      <section className="panel padded">
        <div className="tabs">
          <button type="button" className={tab === "paste" ? "active" : ""} aria-pressed={tab === "paste"} disabled={busy} onClick={() => selectTab("paste")}>Paste Text</button>
          <button type="button" className={tab === "file" ? "active" : ""} aria-pressed={tab === "file"} disabled={busy} onClick={() => selectTab("file")}>Upload File</button>
          <button type="button" className={tab === "link" ? "active" : ""} aria-pressed={tab === "link"} disabled={busy} onClick={() => selectTab("link")}>Import link</button>
        </div>
        {tab === "link" ? <form className="form" onSubmit={(event) => { event.preventDefault(); void fetchLink(true); }}>
          <label>Shared conversation URL<input type="url" placeholder="https://chatgpt.com/share/…" required maxLength={256} value={shareUrl} disabled={busy}
            onChange={(event) => { setShareUrl(event.target.value); setShareDigest(""); setShareDiagnostics(undefined); setPreview(undefined); setImported(undefined); setError(""); }}/></label>
          <p className="muted">Anyone with a public ChatGPT share link may be able to read its contents.</p>
          <label className="checkbox"><input type="checkbox" checked={shareRedact} disabled={busy} onChange={(event) => {
            setShareRedact(event.target.checked); setShareDigest(""); setShareDiagnostics(undefined); setPreview(undefined); setImported(undefined);
          }}/> Redact common credentials and emails before saving</label>
          <div className="actions">
            <button className="button secondary" disabled={busy || !shareUrl.trim()}>Fetch Conversation</button>
            <button type="button" className="button primary" disabled={!shareDigest || busy || !!imported} onClick={() => void fetchLink(false)}>Import conversation</button>
          </div>
        </form> : <form className="form" onSubmit={handleSubmit((value) => process(value, true))}>
          <label>Conversation title<input {...register("title")} onInput={() => setImported(undefined)}/>{errors.title && <small className="danger">{errors.title.message}</small>}</label>
          {tab === "paste" ? <>
            <label>Format<select {...register("kind")} onInput={() => setPreview(undefined)}><option value="text">Text or Markdown</option><option value="json">JSON / ChatGPT export</option></select></label>
            <label>Conversation<textarea rows={10} placeholder="User: Add a staging deployment.&#10;Assistant: Let’s start with Docker Compose." {...register("text")} onInput={() => { setPreview(undefined); setValue("document", 0); setValue("branch", null); }}/></label>
          </> : <label className="drop-zone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => {
            event.preventDefault(); if (!busy) void loadFile(event.dataTransfer.files[0]);
          }}><FileUp size={26}/><b>{fileName || "Drop a conversation here or browse"}</b><small>TXT, Markdown or JSON · up to 2 MB</small>
            <input type="file" accept=".txt,.md,.markdown,.json" onClick={(event) => { event.currentTarget.value = ""; }} onChange={(event) => void loadFile(event.target.files?.[0])} disabled={busy}/></label>}
          {errors.text && <small className="danger">{errors.text.message}</small>}
          <label className="checkbox"><input type="checkbox" {...register("redact")} onInput={() => setPreview(undefined)}/> Redact common credentials and emails before saving</label>
          <div className="actions"><button className="button secondary" disabled={busy}>Preview</button><button type="button" className="button primary" disabled={!preview || busy || !!imported} onClick={handleSubmit((value) => process(value, false))}>Import conversation</button></div>
        </form>}
      </section>
      <section className="panel"><div className="panel-title"><h2>Conversation preview</h2>{preview && <span className="badge">{preview.message_count} messages · {preview.original_tokens.toLocaleString()} tokens</span>}</div>
        {tab === "link" && shareDiagnostics && <ShareDetails diagnostics={shareDiagnostics}/>}
        {busy ? <Loading label="Reading conversation"/> : preview ? <>
          {tab === "link" && <div className="panel-select"><strong>{preview.title}</strong></div>}
          {preview.documents.length > 0 && <label className="panel-select">Conversation in export<select value={getValues("document")} onChange={(event) => changeDocument(Number(event.target.value), null)}>{preview.documents.map((name, i) => <option key={i} value={i}>{name}</option>)}</select></label>}
          {preview.branches.length > 0 && <label className="panel-select">Branch<select value={getValues("branch") ?? ""} onChange={(event) => changeDocument(getValues("document"), event.target.value || null)}><option value="">Active path from export</option>{preview.branches.map((name) => <option key={name}>{name}</option>)}</select></label>}
          <Messages messages={preview.messages}/>
        </> : <Blank title="Preview appears here"/>}</section>
    </div>
  </>;
}

function ShareDetails({ diagnostics }: { diagnostics: ShareDiagnostics }) {
  const parser = { json: "JSON", dom: "DOM", "json+dom": "JSON + DOM" };
  return <div className="padded form">
    {diagnostics.warnings.map((warning) => <Notice key={warning}>{warning}</Notice>)}
    <details className="form-details">
      <summary>Import diagnostics</summary>
      <dl className="form-grid muted">
        <div><dt>Fetch method</dt><dd>{diagnostics.fetch_method === "playwright" ? "Playwright" : "HTTPX"}</dd></div>
        <div><dt>Transcript source</dt><dd>{diagnostics.parse_method ? parser[diagnostics.parse_method] : "Unavailable"}</dd></div>
        <div><dt>Messages extracted</dt><dd>{diagnostics.message_count} ({diagnostics.user_count} user, {diagnostics.assistant_count} assistant)</dd></div>
        <div><dt>Import latency</dt><dd>{diagnostics.latency_ms} ms</dd></div>
        <div><dt>Completeness</dt><dd>{diagnostics.completeness === "complete" ? "Verified" : "Review needed"}</dd></div>
        {diagnostics.fallback_reason && <div><dt>Fallback reason</dt><dd>{diagnostics.fallback_reason}</dd></div>}
        {diagnostics.failure_reason && <div><dt>Failure reason</dt><dd>{diagnostics.failure_reason}</dd></div>}
      </dl>
    </details>
  </div>;
}
