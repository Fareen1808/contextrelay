"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowDownToLine, ArrowRight, BarChart3, Database, Files, Layers3, LayoutGrid, Moon, ScanLine, Settings2, Sparkles, Sun, Upload } from "lucide-react";
import { api } from "@/lib/api";
import { defaults } from "@/lib/preferences";
import type { BackendSettings, Conversation, PackageSummary, Preferences, Section } from "@/lib/types";
import { Blank, Loading, Notice, date, errorText, percent } from "./ui";
import { ImportPage } from "./import-page";
import { GeneratePage, InspectorPage } from "./generate-page";
import { SettingsPage } from "./settings-page";
import { BenchmarkPage } from "./benchmark-page";

const navigation = [
  { path: "workspace", title: "Overview", icon: LayoutGrid },
  { path: "import", title: "Import conversation", icon: Upload },
  { path: "generate", title: "Generate context", icon: Sparkles },
  { path: "inspector", title: "Context inspector", icon: ScanLine },
  { path: "benchmarks", title: "Benchmark lab", icon: BarChart3 },
  { path: "settings", title: "Settings", icon: Settings2 },
] as const;

export function Workspace({ section, conversation, packageId }: { section: Section; conversation?: string; packageId?: string }) {
  const [preferences, setPreferences] = useState<Preferences>(defaults);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [packages, setPackages] = useState<PackageSummary[]>([]);
  const [settings, setSettings] = useState<BackendSettings>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState("");

  async function reload() {
    try {
      const [nextConversations, nextPackages, nextSettings] = await Promise.all([
        api<Conversation[]>("/conversations"), api<PackageSummary[]>("/context"), api<BackendSettings>("/settings"),
      ]);
      setConversations(nextConversations); setPackages(nextPackages); setSettings(nextSettings); setError("");
    } catch (reason) { setError(errorText(reason)); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    let mounted = true;
    void Promise.resolve().then(() => {
      if (!mounted) return;
      const saved = localStorage.getItem("relay-preferences");
      if (saved) {
        try { setPreferences({ ...defaults, ...JSON.parse(saved) }); } catch { localStorage.removeItem("relay-preferences"); }
      }
      return reload();
    });
    return () => { mounted = false; };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = preferences.theme;
  }, [preferences.theme]);
  useEffect(() => {
    if (!toast) return;
    const timeout = setTimeout(() => setToast(""), 3600);
    return () => clearTimeout(timeout);
  }, [toast]);

  function save(next: Preferences) {
    setPreferences(next);
    localStorage.setItem("relay-preferences", JSON.stringify(next));
  }

  const page = navigation.find((item) => item.path === section)!;
  return <div className="workspace">
    <aside className="sidebar">
      <Link href="/" className="brand"><span className="brand-icon"><Layers3 size={19}/></span>ContextRelay</Link>
      <span className="nav-label">WORKSPACE</span>
      <nav aria-label="Workspace">{navigation.map(({ path, title, icon: Icon }) =>
        <Link key={path} href={"/" + path} className={section === path ? "current" : ""} aria-current={section === path ? "page" : undefined}><Icon size={17}/><span>{title}</span></Link>)}</nav>
      <div className="sidebar-footer"><span className="dot"/> {settings?.demo ? "Public demo" : settings ? "Local workspace" : "Workspace"}</div>
    </aside>
    <div className="work-area">
      <header className="topbar"><span><page.icon size={16}/>{page.title}</span><button className="icon-button" aria-label="Toggle color theme" onClick={() => save({ ...preferences, theme: preferences.theme === "light" ? "dark" : "light" })}>{preferences.theme === "light" ? <Moon size={18}/> : <Sun size={18}/>}</button></header>
      <main className="main-area">
        {error && <Notice error>{error} <button className="text-button" onClick={() => void reload()}>Retry</button></Notice>}
        {loading && <Loading/>}
        {!loading && section === "workspace" && <Dashboard conversations={conversations} packages={packages} onDelete={async (conversation) => {
          if (!window.confirm("Delete this conversation and all of its context packages?")) return;
          try { await api("/conversations/" + conversation.id, { method: "DELETE" }); await reload(); setToast("Conversation deleted"); }
          catch (reason) { setError(errorText(reason)); }
        }}/>}
        {!loading && section === "import" && <ImportPage preferences={preferences} onDone={reload} notify={setToast}/>}
        {!loading && section === "generate" && <GeneratePage key={conversation} initialConversation={conversation} conversations={conversations} preferences={preferences} settings={settings} onDone={reload} notify={setToast}/>}
        {!loading && section === "inspector" && <InspectorPage key={packageId} initialPackage={packageId} conversations={conversations} packages={packages} notify={setToast}/>}
        {!loading && section === "benchmarks" && <BenchmarkPage settings={settings}/>}
        {!loading && section === "settings" && <SettingsPage preferences={preferences} settings={settings} onSave={(value) => { save(value); setToast("Settings saved"); }}/>}
      </main>
    </div>
    {toast && <div className="toast" role="status"><span className="dot"/>{toast}</div>}
  </div>;
}

function Dashboard({ conversations, packages, onDelete }: {
  conversations: Conversation[]; packages: PackageSummary[]; onDelete: (conversation: Conversation) => void;
}) {
  const metrics = [
    { label: "Conversations", value: conversations.length, icon: Files },
    { label: "Indexed messages", value: conversations.filter((item) => item.indexed).reduce((sum, item) => sum + item.message_count, 0), icon: Database },
    { label: "Context packages", value: packages.length, icon: Layers3 },
    { label: "Average compression", value: packages.length ? percent(packages.reduce((sum, item) => sum + item.metrics.compression, 0) / packages.length) : "—", icon: ArrowDownToLine },
  ];
  const activity = [...conversations.map((item) => ({ id: item.id, title: item.title, date: item.created, type: "Import" })),
    ...packages.map((item) => ({ id: item.id, title: item.task, date: item.created, type: "Context package" }))]
    .sort((a, b) => b.date.localeCompare(a.date)).slice(0, 6);
  return <>
    <div className="page-heading"><div><h1>Overview</h1><p>Manage conversation history and prepare context for your next task.</p></div><Link href="/import" className="button primary"><Upload size={16}/> Import conversation</Link></div>
    <div className="stats">{metrics.map(({ label, value, icon: Icon }) => <article className="panel stat" key={label}><div><span>{label}</span><Icon size={17}/></div><strong>{value}</strong></article>)}</div>
    <div className="dashboard-grid">
      <section className="panel"><div className="panel-title"><h2>Conversations</h2><Link href="/generate" className="text-button">Generate <ArrowRight size={14}/></Link></div>
        {conversations.length ? conversations.map((item) => <div key={item.id} className="row"><div><strong>{item.title}</strong><p>{item.message_count} messages · {item.original_tokens.toLocaleString()} tokens</p></div><button className="text-button danger" onClick={() => onDelete(item)}>Delete</button></div>) : <Blank title="No conversations yet"><Link className="text-button" href="/import">Import a conversation or try a sample</Link></Blank>}</section>
      <section className="panel"><div className="panel-title"><h2>Recent activity</h2></div>
        {activity.length ? activity.map((item) => <div key={item.id} className="row"><div><strong>{item.title}</strong><p>{date(item.date)}</p></div><span className="badge">{item.type}</span></div>) : <Blank title="No activity yet"/>}</section>
    </div>
  </>;
}
