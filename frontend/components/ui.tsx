"use client";

import { AlertCircle, FileText, LoaderCircle } from "lucide-react";
import type { Message } from "@/lib/types";

export function Notice({ children, error = false }: { children: React.ReactNode; error?: boolean }) {
  return <div className={"notice " + (error ? "error" : "")} role={error ? "alert" : "status"}><AlertCircle size={16}/><div>{children}</div></div>;
}

export function Blank({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="blank"><FileText size={23}/><strong>{title}</strong>{children}</div>;
}

export function Loading({ label = "Loading workspace" }: { label?: string }) {
  return <div className="loading" role="status"><LoaderCircle className="spin" size={16}/>{label}<div className="skeleton"/></div>;
}

export function Messages({ messages, active, onSelect }: { messages: Message[]; active?: string; onSelect?: (id: string) => void }) {
  return <div className="message-list">{messages.map((message) => <article key={message.id} id={"source-" + message.id} className={"message " + (active === message.id ? "highlight" : "")}>
    <header><span className={"badge " + (message.role === "user" ? "positive" : "")}>{message.role}</span>{onSelect ? <button className="text-button mono" onClick={() => onSelect(message.id)}>{message.id}</button> : <span className="mono muted">{message.id}</span>}</header>
    <pre>{message.content}</pre>
    {!!message.metadata?.attachments?.length && <small className="muted">
      Attachment metadata only · {message.metadata.attachments.map((item) => item.name ?? item.media_type ?? item.kind).join(", ")}
    </small>}
  </article>)}</div>;
}

export const percent = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 }) + "%";
export const date = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const errorText = (error: unknown) => error instanceof Error ? error.message : "Something went wrong";
