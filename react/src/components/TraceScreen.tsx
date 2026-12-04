import { useEffect, useMemo, useState } from "react";
import { api, type Message, type TurnTotals, type TurnTrace } from "../api";
import { cost, latency, tokens } from "../format";

/** The color of each kind of step, as in the design. */
export const KIND_COLORS: Record<string, string> = {
  agent: "#4C5FE6",
  "model call": "#A9B2F8",
  "MCP tool": "#C7791F",
  "API tool": "#1E8A7A",
  function: "#C3C5D4",
};
const KIND_NAMES: Record<string, string> = {
  agent: "Agent", "model call": "Model call", "MCP tool": "MCP tool", "API tool": "API tool", function: "Function",
};
// How far a step inside another step moves to the right.
const INDENT_PX = 18;

interface Turn {
  number: number;
  message: Message;
  traceId: string | null;
}

/** Each message of the person, with the trace id kept on its reply row (spec 014). */
export function turnsOf(messages: Message[]): Turn[] {
  const turns: Turn[] = [];
  messages.forEach((m, i) => {
    if (m.role !== "user") return;
    const reply = messages[i + 1];
    turns.push({ number: turns.length + 1, message: m, traceId: reply?.role === "assistant" ? reply.trace_id ?? null : null });
  });
  return turns;
}

/**
 * Spec 011 and 014: the Session trace screen. It lists the turns of the chat. A click on a turn asks the
 * API for its trace, and the API reads it from Langfuse. Only step names, time, tokens and cost.
 */
export function TraceScreen({ sessionId, messages }: { sessionId: string; messages: Message[] }) {
  const turns = useMemo(() => turnsOf(messages), [messages]);
  const [totals, setTotals] = useState<Record<string, TurnTotals>>({});
  const [totalsError, setTotalsError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [trace, setTrace] = useState<TurnTrace | null>(null);
  const [traceError, setTraceError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let open = true;
    setTotalsError(null);
    api.sessionTrace(sessionId)
      .then((found) => open && setTotals(Object.fromEntries(found.turns.map((t) => [t.trace_id, t]))))
      .catch((error: Error) => open && setTotalsError(error.message));
    return () => { open = false; };
  }, [sessionId, messages.length, attempt]);

  // The latest turn with a trace opens first.
  useEffect(() => {
    const traced = turns.filter((t) => t.traceId);
    if (!chosen || !traced.some((t) => t.traceId === chosen)) setChosen(traced.at(-1)?.traceId ?? null);
  }, [turns, chosen]);

  useEffect(() => {
    if (!chosen) { setTrace(null); return; }
    let open = true;
    setLoading(true);
    setTraceError(null);
    api.turnTrace(sessionId, chosen)
      .then((found) => open && setTrace(found))
      .catch((error: Error) => { if (open) { setTrace(null); setTraceError(error.message); } })
      .finally(() => open && setLoading(false));
    return () => { open = false; };
  }, [sessionId, chosen, attempt]);

  const known = Object.values(totals);
  const sum = (pick: (t: TurnTotals) => number) => known.reduce((s, t) => s + pick(t), 0);
  const chosenTurn = turns.find((t) => t.traceId === chosen);

  return (
    <main className="trace-main">
      <header className="trace-header">
        <div className="stack-2">
          <h1 className="page-title">Session <span className="accent">trace</span>.</h1>
          <span className="mono small muted">{sessionId}</span>
        </div>
        <a href={`#/s/${sessionId}`} className="button-secondary">Back to chat</a>
      </header>

      <div className="trace-content">
        <div className="panel stats">
          <Stat label="Turns" value={String(turns.length)} />
          <Stat label="Total tokens" value={known.length ? tokens(sum((t) => t.tokens)) : "–"} />
          <Stat label="Session cost" value={known.length ? cost(sum((t) => t.cost)) : "–"} />
          <Stat label="Average latency" value={known.length ? latency(sum((t) => t.latency_ms) / known.length) : "–"} />
        </div>
        {totalsError && <p className="small muted no-margin" role="status">{totalsError}</p>}

        <div className="trace-columns">
          <nav aria-label="Turns" className="turns">
            <h2 className="eyebrow muted">Turns</h2>
            {turns.length === 0 && <p className="small muted">This chat has no messages yet.</p>}
            {turns.map((t) => {
              const found = t.traceId ? totals[t.traceId] : undefined;
              const label = `${t.number} · ${t.message.kind ?? "message"}`;
              const body = (
                <>
                  <span className="strong">{label}</span>
                  <span className="small muted">“{t.message.content}”</span>
                  {found && (
                    <span className="mono small muted">
                      {latency(found.latency_ms)} · {tokens(found.tokens)} tok · {cost(found.cost)}
                    </span>
                  )}
                  {!t.traceId && <span className="small muted">No trace</span>}
                </>
              );
              return t.traceId ? (
                <button key={t.message.id} type="button" className={`turn turn-button${t.traceId === chosen ? " active" : ""}`}
                  aria-pressed={t.traceId === chosen} onClick={() => setChosen(t.traceId)}>
                  {body}
                </button>
              ) : (
                <div key={t.message.id} className="turn">{body}</div>
              );
            })}
          </nav>

          <section className="panel trace-steps" aria-label="What ran, in order">
            <h2 className="eyebrow muted">
              {chosenTurn ? `Turn ${chosenTurn.number} · what ran, in order` : "What ran, in order"}
            </h2>
            <Legend />
            {!chosen && <p className="muted no-margin">No turn of this chat has a trace yet.</p>}
            {loading && <p className="muted no-margin">Reading the trace from Langfuse…</p>}
            {traceError && !loading && (
              <div className="trace-error">
                <p className="muted no-margin" role="status">{traceError}</p>
                <button type="button" className="button-secondary" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
              </div>
            )}
            {trace && !loading && <Steps trace={trace} />}
            <p className="small muted no-margin">
              Step names, time, tokens and cost only. The text sent to the model stays in Langfuse.
            </p>
          </section>
        </div>
      </div>
    </main>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div><div className="small muted">{label}</div><div className="mono stat-value">{value}</div></div>;
}

function Legend() {
  return (
    <div className="trace-legend small muted">
      {Object.entries(KIND_NAMES).map(([kind, name]) => (
        <span key={kind}><i style={{ background: KIND_COLORS[kind] }} />{name}</span>
      ))}
    </div>
  );
}

function Steps({ trace }: { trace: TurnTrace }) {
  const whole = Math.max(trace.latency_ms, 1);
  return (
    <div className="trace-grid" role="table" aria-label="Steps">
      <div role="row" className="trace-row trace-head small muted">
        <span role="columnheader">Step</span>
        <span role="columnheader" aria-label="When it ran" />
        <span role="columnheader">Time</span>
        <span role="columnheader">Tokens</span>
        <span role="columnheader">Cost</span>
      </div>
      {trace.steps.map((s, i) => (
        <div role="row" key={i} className="trace-row">
          <span role="cell" className="trace-name" style={{ paddingLeft: s.depth * INDENT_PX }} title={s.model ?? undefined}>
            <span>{s.name}</span>
            {s.model && <span className="trace-model small muted mono">{s.model}</span>}
          </span>
          <span role="cell" className="trace-track">
            <i style={{
              marginLeft: `${(s.start_ms / whole) * 100}%`,
              width: `${Math.max((s.latency_ms / whole) * 100, 0.5)}%`,
              background: KIND_COLORS[s.kind] ?? KIND_COLORS.function,
            }} />
          </span>
          <span role="cell" className="mono small">{latency(s.latency_ms)}</span>
          <span role="cell" className="mono small">{s.tokens ? tokens(s.tokens) : "–"}</span>
          <span role="cell" className="mono small">{s.cost ? cost(s.cost) : "–"}</span>
        </div>
      ))}
      <div role="row" className="trace-row trace-total small">
        <span role="cell" className="strong">Whole turn</span>
        <span role="cell" />
        <span role="cell" className="mono">{latency(trace.latency_ms)}</span>
        <span role="cell" className="mono">{tokens(trace.tokens)}</span>
        <span role="cell" className="mono">{cost(trace.cost)}</span>
      </div>
    </div>
  );
}
