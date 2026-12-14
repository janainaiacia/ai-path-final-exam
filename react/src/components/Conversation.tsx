import { useEffect, useRef, useState } from "react";
import type { Card, Compared, Kind, Recipe, StepEvent } from "../api";
import { stepNames, words } from "../words";
import { Comparison } from "./Comparison";
import { FullRecipe } from "./FullRecipe";
import { Check, Leaf, Send } from "./icons";
import { RecipeCards } from "./RecipeCards";

/** One message on screen. A reply can bring cards, a comparison, or the full recipe. */
export interface ChatItem {
  key: string;
  role: "user" | "assistant";
  content: string;
  kind?: Kind | null;
  cards?: Card[];
  compared?: Compared[];
  recipe?: Recipe | null;
}

// Spec 011: starter prompts tagged en, es, and pt. "Write in any language" is the point of the screen.
const STARTERS = [
  { text: "A low-carb Italian dinner", language: "en" },
  { text: "Una cena vegana en 20 minutos", language: "es" },
  { text: "Um café da manhã rico em proteína", language: "pt" },
];

interface Props {
  items: ChatItem[];
  language: string | null;
  quickReplies: string[];
  sending: boolean;
  /** The steps of the message on its way that already finished (spec 015). */
  progress?: StepEvent[];
  error: string | null;
  notice?: string | null;
  onSend: (text: string) => void;
  onPick: (card: Card) => void;
}

export function Conversation({ items, language, quickReplies, sending, progress = [], error, notice, onSend, onPick }: Props) {
  const [draft, setDraft] = useState("");
  // The language of this message is known after "read the message": the person can switch language in
  // any message. Before that, the screen shows only dots, so it never shows words in the wrong language.
  const progressLanguage = progress.at(-1)?.language ?? null;
  const done = progressLanguage ? stepNames(progress.map((s) => s.node), progressLanguage) : [];
  const log = useRef<HTMLDivElement>(null);

  // Keep the newest message in view.
  useEffect(() => {
    log.current?.scrollTo?.({ top: log.current.scrollHeight });
  }, [items.length, sending, done.length]);

  function submit(text: string) {
    const message = text.trim();
    if (!message || sending) return;
    setDraft("");
    onSend(message);
  }

  return (
    <section aria-label="Conversation" className="conversation">
      <div role="log" aria-label="Messages" tabIndex={0} className="log" ref={log}>
        {items.length === 0 && !sending ? (
          <div className="intro">
            <span className="intro-icon"><Leaf /></span>
            <h2 className="intro-title">What would you like to eat today?</h2>
            <p className="muted intro-text">
              Tell me what you’re craving, any diet and how much time you have. Write in any language and I’ll reply in yours.
            </p>
            <div className="starters">
              {STARTERS.map((s) => (
                <button key={s.text} type="button" className="starter" onClick={() => submit(s.text)}>
                  <span>{s.text}</span><span className="mono small muted">{s.language}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          items.map((item) => (item.role === "user" ? (
            <div key={item.key} className="bubble-user">{item.content}</div>
          ) : (
            <div key={item.key} className="bot">
              <span className="bot-avatar"><Leaf /></span>
              <div className="bot-body">
                <p className="bot-text">{item.content}</p>
                {item.cards && item.cards.length > 0 && (
                  <RecipeCards cards={item.cards} language={language} onPick={onPick} disabled={sending} />
                )}
                {item.compared && item.compared.length > 0 && <Comparison rows={item.compared} language={language} />}
                {item.recipe && <FullRecipe recipe={item.recipe} chatLanguage={language} />}
              </div>
            </div>
          )))
        )}
        {sending && (
          <div className="bot" aria-live="polite">
            <span className="bot-avatar"><Leaf /></span>
            <div className="bot-body">
              {progressLanguage
                ? <p className="bot-text muted">{words(progressLanguage).thinking}</p>
                : <p className="bot-text muted typing" aria-label="…"><span /><span /><span /></p>}
              {done.length > 0 && (
                <ul className="progress small muted" aria-label="Steps so far">
                  {done.map((name) => <li key={name}><Check size={12} />{name}</li>)}
                </ul>
              )}
            </div>
          </div>
        )}
        {notice && <p role="status" className="notice">{notice}</p>}
        {error && <p role="alert" className="error">{error}</p>}
      </div>
      <div className="composer">
        {quickReplies.length > 0 && !sending && (
          <div className="quick-replies">
            {quickReplies.map((q) => (
              <button key={q} type="button" className="quick" onClick={() => submit(q)}>{q}</button>
            ))}
          </div>
        )}
        <form className="composer-box" onSubmit={(e) => { e.preventDefault(); submit(draft); }}>
          <label htmlFor="composer" className="visually-hidden">Message TastyAI</label>
          <input id="composer" type="text" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={2000}
            placeholder={words(language).placeholder} disabled={sending} />
          <button type="submit" aria-label="Send message" className="send" disabled={sending || !draft.trim()}>
            <Send />
          </button>
        </form>
      </div>
    </section>
  );
}
