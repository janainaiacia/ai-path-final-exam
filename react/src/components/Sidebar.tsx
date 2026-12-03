import { useState } from "react";
import type { SessionItem } from "../api";
import { Leaf, Panel, Pulse } from "./icons";

interface Props {
  sessions: SessionItem[];
  currentId: string | null;
  onTrace: boolean;
}

/** The session list. Spec 006: only chats with at least one message, newest first. */
export function Sidebar({ sessions, currentId, onTrace }: Props) {
  const [open, setOpen] = useState(true);
  const traceHref = currentId ? `#/s/${currentId}/trace` : undefined;

  if (!open) {
    return (
      <aside aria-label="Sessions" className="sidebar sidebar-closed">
        <span className="logo"><Leaf /></span>
        <button type="button" className="icon-button raised" aria-label="Expand menu" aria-expanded="false" onClick={() => setOpen(true)}>
          <Panel size={18} />
        </button>
        {traceHref && <a href={traceHref} aria-label="Session trace" className="icon-button raised trace-link-small"><Pulse /></a>}
      </aside>
    );
  }

  return (
    <aside aria-label="Sessions" className="sidebar">
      <div className="brand">
        <span className="logo"><Leaf /></span>
        <span className="brand-name">TastyAI</span>
        <button type="button" className="icon-button" aria-label="Collapse menu" aria-expanded="true" onClick={() => setOpen(false)}>
          <Panel size={18} />
        </button>
      </div>
      <nav aria-label="Recent sessions" className="session-list">
        <div className="eyebrow muted session-heading">Recent</div>
        {sessions.length === 0 && <p className="small muted session-empty">Your chats show up here after the first message.</p>}
        {sessions.map((s) => (
          <a key={s.id} href={`#/s/${s.id}`} className="session-link" aria-current={s.id === currentId && !onTrace ? "page" : undefined}>
            {s.title}
          </a>
        ))}
      </nav>
      {traceHref && (
        <a href={traceHref} className={`trace-link${onTrace ? " active" : ""}`} aria-current={onTrace ? "page" : undefined}>
          <Pulse />Session trace
        </a>
      )}
    </aside>
  );
}
