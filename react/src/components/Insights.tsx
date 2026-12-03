import { useState, type ReactNode } from "react";
import type { Card, Fact, Kind, LongTermMemory, Step } from "../api";
import { cost, latency, tokens, totals } from "../format";
import { LANGUAGE_NAMES } from "../words";
import { Cards, Chat, Check, Clock, Close, Lock, Pulse, Star } from "./icons";

export interface LastReply {
  kind: Kind;
  language: string;
  steps: Step[];
}

/** Context: what belongs to the open chat only (spec 012). */
export interface ChatContext {
  mealRules: string[];
  onScreen: Card[];
  recentMessages: number;
}

interface Props {
  sessionId: string | null;
  context: ChatContext;
  memory: LongTermMemory | null;
  learned: number[];
  onRemove: (fact: Fact) => void;
  onClear: () => void;
  lastReply: LastReply | null;
}

/**
 * Spec 011: Insights reads the API. It never shows the key or the system prompt.
 * Spec 012: Memory has two parts. "This chat" is Context: it changes with the open chat.
 * "Long-term" is the same in every chat: semantic facts, picked dishes, and the rules in the code.
 */
// On a narrow screen, Insights covers the chat, so it starts closed there.
const startsOpen = () => typeof window.matchMedia !== "function" || window.matchMedia("(min-width: 901px)").matches;

export function Insights({ sessionId, context, memory, learned, onRemove, onClear, lastReply }: Props) {
  const [open, setOpen] = useState(startsOpen);
  const facts = memory?.facts ?? [];
  const of = (kind: Fact["kind"]) => facts.filter((f) => f.kind === kind);
  const language = of("language")[0]?.value ?? null;
  const preferences = facts.filter((f) => f.kind !== "language");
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
            <div className="row-between">
              <h3 className="eyebrow muted">Memory</h3>
              <button type="button" className="text-button" onClick={onClear} disabled={preferences.length === 0}>
                Clear preferences
              </button>
            </div>

            <section aria-label="This chat" className="stack-14">
              <Group name="This chat" note="Context. Only for the open chat." />
              <Row icon={<Clock size={14} />} tone="tone-orange" name="Rules for this meal" note="this meal only">
                {context.mealRules.length === 0 ? <span className="muted">None</span> : (
                  <div className="badges">
                    {context.mealRules.map((rule) => <span key={rule} className="badge tone-orange">{rule}</span>)}
                  </div>
                )}
              </Row>
              <Row icon={<Cards size={14} />} tone="tone-neutral" name={`Recipes on screen · ${context.onScreen.length}`}>
                {context.onScreen.length === 0 ? <span className="muted">None yet</span> : (
                  <ul className="plain-list">
                    {context.onScreen.map((r) => <li key={r.id}>{r.title}</li>)}
                  </ul>
                )}
              </Row>
              <Row icon={<Chat size={14} />} tone="tone-neutral" name={`Recent messages · ${context.recentMessages}`}>
                <span className="muted small">Since your latest new request. The model reads these.</span>
              </Row>
            </section>

            <section aria-label="Long-term" className="stack-14">
              <Group name="Long-term" note="Kept for new chats. Remove any of them." />
              {memory === null ? <span className="muted">Not loaded</span> : (
                <>
                  <div className="row-between baseline">
                    <span className="muted">Language</span>
                    {language
                      ? <span className="strong">{LANGUAGE_NAMES[language] ?? language} <span className="mono small muted">{language}</span></span>
                      : <span className="muted">Not known yet</span>}
                  </div>
                  <FactRow name="Avoid" note="strict filter" tone="tone-indigo" icon={<Lock size={14} />}
                    facts={of("avoid")} learned={learned} onRemove={onRemove} />
                  <FactRow name="Diet" note="strict filter" tone="tone-indigo" icon={<Lock size={14} />}
                    facts={of("diet")} learned={learned} onRemove={onRemove} />
                  <FactRow name="Prefer" note="ranking boost" tone="tone-purple" icon={<Star size={14} />}
                    facts={of("prefer")} learned={learned} onRemove={onRemove} />
                  <Row icon={<Check size={14} />} tone="tone-green" name="Picked dishes">
                    {memory.picks.length === 0 ? <span className="muted">None yet</span> : (
                      <ul className="plain-list">
                        {memory.picks.map((p, i) => (
                          <li key={`${p.recipe_id}-${i}`}>{p.title} <span className="mono small muted">{p.picked_at.slice(0, 10)}</span></li>
                        ))}
                      </ul>
                    )}
                  </Row>
                </>
              )}
            </section>

            <section aria-label="Rules TastyAI always follows" className="stack-6">
              <Group name="Rules TastyAI always follows" note="The same for everyone. Written in the code." />
              <ul className="plain-list muted small">
                {(memory?.rules ?? []).map((rule) => <li key={rule}>{rule}</li>)}
              </ul>
            </section>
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

function Group({ name, note }: { name: string; note: string }) {
  return (
    <div className="memory-group">
      <h4 className="memory-group-name">{name}</h4>
      <span className="small muted">{note}</span>
    </div>
  );
}

function Row({ icon, tone, name, note, children }: { icon: ReactNode; tone: string; name: string; note?: string; children: ReactNode }) {
  return (
    <div className="insight-row">
      <span className={`insight-icon ${tone}`}>{icon}</span>
      <div className="insight-body">
        <div className="strong">{name}{note && <span className="small muted normal"> · {note}</span>}</div>
        {children}
      </div>
    </div>
  );
}

/** Each fact is one badge with its own remove button. A fact learned from the last message is marked "new". */
function FactRow({ name, note, tone, icon, facts, learned, onRemove }: {
  name: string; note: string; tone: string; icon: ReactNode; facts: Fact[]; learned: number[]; onRemove: (fact: Fact) => void;
}) {
  return (
    <Row icon={icon} tone={tone} name={name} note={note}>
      {facts.length === 0 ? <span className="muted">None</span> : (
        <div className="stack-4">
          {facts.map((f) => (
            <div key={f.id} className={`fact ${tone}`}>
              <span>
                {f.value}
                {learned.includes(f.id) && <span className="fact-new">new</span>}
                {f.other_names.length > 0 && <span className="small fact-names"> · also {f.other_names.join(", ")}</span>}
              </span>
              <button type="button" className="fact-remove" aria-label={`Remove ${f.value}`} onClick={() => onRemove(f)}>
                <Close size={14} />
              </button>
            </div>
          ))}
        </div>
      )}
    </Row>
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
