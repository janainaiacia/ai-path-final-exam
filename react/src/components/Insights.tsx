import { useState, type ReactNode } from "react";
import type { Card, Kind, Step } from "../api";
import { cost, latency, tokens, totals } from "../format";
import { LANGUAGE_NAMES } from "../words";
import { Cards, Close, Globe, Pulse } from "./icons";

export interface LastReply {
  kind: Kind;
  language: string;
  steps: Step[];
}

interface Props {
  sessionId: string | null;
  language: string | null;
  recipes: Card[];
  lastReply: LastReply | null;
}

/**
 * Spec 011: Insights reads the API. It shows the language, the recipes returned in this chat,
 * and the real numbers of the last reply. It never shows the key or the system prompt.
 * The memory groups come in a later step.
 */
// On a narrow screen, Insights covers the chat, so it starts closed there.
const startsOpen = () => typeof window.matchMedia !== "function" || window.matchMedia("(min-width: 901px)").matches;

export function Insights({ sessionId, language, recipes, lastReply }: Props) {
  const [open, setOpen] = useState(startsOpen);
  return (
    <>
      <div className="insights-toggle-wrap">
        <button type="button" className="insights-toggle" onClick={() => setOpen(!open)}
          aria-label={open ? "Hide insights" : "Show insights"} aria-expanded={open}>
          <Pulse />Insights
        </button>
      </div>
      {open && (
        <aside aria-label="Insights" className="insights">
          <div className="row-between">
            <h2 className="insights-title">Insights</h2>
            <button type="button" className="icon-button insights-close" aria-label="Hide insights" onClick={() => setOpen(false)}>
              <Close />
            </button>
          </div>

          <section className="stack-14">
            <h3 className="eyebrow muted">This chat</h3>
            <Row icon={<Globe size={14} />} tone="tone-indigo" name="Language">
              {language ? (
                <span><span className="strong">{LANGUAGE_NAMES[language] ?? language}</span> <span className="mono small muted">{language}</span></span>
              ) : (
                <span className="muted">Set by your first message</span>
              )}
            </Row>
            <Row icon={<Cards size={14} />} tone="tone-neutral" name={`Recipes returned · ${recipes.length}`}>
              {recipes.length === 0 ? (
                <span className="muted">None yet</span>
              ) : (
                <ul className="plain-list">
                  {recipes.map((r) => <li key={r.id}>{r.title}</li>)}
                </ul>
              )}
            </Row>
          </section>

          <section className="stack-14 divided">
            <div className="row-between">
              <h3 className="eyebrow muted">Last reply</h3>
              {lastReply && <span className="pill mono">{lastReply.language} / {lastReply.kind}</span>}
            </div>
            {lastReply ? <LastReplyBox steps={lastReply.steps} /> : (
              <p className="muted no-margin">No reply yet. Time, tokens, cost and models show up after a reply.</p>
            )}
            {sessionId && <a href={`#/s/${sessionId}/trace`} className="outline-link">View full trace</a>}
          </section>
        </aside>
      )}
    </>
  );
}

function Row({ icon, tone, name, children }: { icon: ReactNode; tone: string; name: string; children: ReactNode }) {
  return (
    <div className="insight-row">
      <span className={`insight-icon ${tone}`}>{icon}</span>
      <div className="insight-body">
        <div className="strong">{name}</div>
        {children}
      </div>
    </div>
  );
}

/** The numbers come from the steps POST /chat returned. The cost is the real cost from OpenRouter. */
function LastReplyBox({ steps }: { steps: Step[] }) {
  const t = totals(steps);
  const models = [...new Set(steps.map((s) => s.model).filter((m): m is string => Boolean(m)))];
  return (
    <>
      <div className="metrics">
        <Metric name="Latency" value={latency(t.latencyMs)} />
        <Metric name="Tokens" value={tokens(t.tokens)} />
        <Metric name="Est. cost" value={cost(t.cost)} />
      </div>
      <div className="stack-6">
        <div className="small muted">Steps</div>
        {steps.map((s, i) => (
          <div key={i} className="row-between baseline">
            <span>{s.name} <span className="small muted">· {s.kind}</span></span>
            <span className="mono small muted right nowrap">{latency(s.latency_ms)}</span>
          </div>
        ))}
      </div>
      <div className="stack-6">
        <div className="small muted">Models</div>
        {models.length === 0 ? <div className="small muted">No model ran on this reply.</div>
          : models.map((m) => <div key={m} className="mono small">{m}</div>)}
      </div>
    </>
  );
}

function Metric({ name, value }: { name: string; value: string }) {
  return (
    <div className="metric">
      <div className="small muted">{name}</div>
      <div className="mono metric-value">{value}</div>
    </div>
  );
}
