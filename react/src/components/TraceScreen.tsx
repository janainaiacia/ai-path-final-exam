import type { Message } from "../api";

/**
 * Spec 011: the Session trace screen. This step shows the screen and the turns of the chat.
 * The step list comes from Langfuse in a later step.
 */
export function TraceScreen({ sessionId, messages }: { sessionId: string; messages: Message[] }) {
  const turns = messages.filter((m) => m.role === "user");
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
          <div><div className="small muted">Turns</div><div className="mono stat-value">{turns.length}</div></div>
        </div>

        <div className="trace-columns">
          <nav aria-label="Turns" className="turns">
            <h2 className="eyebrow muted">Turns</h2>
            {turns.length === 0 && <p className="small muted">This chat has no messages yet.</p>}
            {turns.map((m, i) => (
              <div key={m.id} className="turn">
                <span className="strong">{i + 1} · {m.kind ?? "message"}</span>
                <span className="small muted">“{m.content}”</span>
              </div>
            ))}
          </nav>
          <section className="panel trace-steps">
            <h2 className="eyebrow muted">What ran, in order</h2>
            <p className="muted no-margin">
              The steps of each turn, with their time, tokens and cost, come from Langfuse in a later step.
            </p>
          </section>
        </div>
      </div>
    </main>
  );
}
