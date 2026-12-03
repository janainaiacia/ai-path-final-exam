import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Card, type Message, type SessionInfo, type SessionItem } from "./api";
import { Conversation, type ChatItem } from "./components/Conversation";
import { Check, Globe, Plus } from "./components/icons";
import { Insights, type LastReply } from "./components/Insights";
import { Sidebar } from "./components/Sidebar";
import { TraceScreen } from "./components/TraceScreen";
import { LANGUAGE_NAMES, words } from "./words";

// The screens: #/ is a new chat, #/s/<id> is a chat, #/s/<id>/trace is its trace.
type Route = { screen: "chat"; id: string | null } | { screen: "trace"; id: string };

export function parseRoute(hash: string): Route {
  const match = hash.match(/^#\/s\/([0-9a-f-]{36})(\/trace)?$/i);
  if (!match) return { screen: "chat", id: null };
  return match[2] ? { screen: "trace", id: match[1] } : { screen: "chat", id: match[1] };
}

/** An old chat comes back with its cards (spec 006), and with its picks and compares (spec 011, Changes). */
export function toItems(messages: Message[]): ChatItem[] {
  return messages.map((m) => ({
    key: `m${m.id}`, role: m.role, content: m.content, kind: m.kind, cards: m.cards,
    recipe: m.recipe ?? null, compared: m.compared ?? undefined,
  }));
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [info, setInfo] = useState<SessionInfo | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [items, setItems] = useState<ChatItem[]>([]);
  const [quickReplies, setQuickReplies] = useState<string[]>([]);
  const [lastReply, setLastReply] = useState<LastReply | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A short note that is not an error, such as "that chat no longer exists".
  const [notice, setNotice] = useState<string | null>(null);
  // A chat this screen just created has nothing to load: its first message is on its way.
  const created = useRef<string | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshSessions = useCallback(() => {
    api.sessions().then(setSessions).catch(() => setSessions([]));
  }, []);

  useEffect(refreshSessions, [refreshSessions]);

  // Open the chat of the route: its language, its messages, and its cards.
  useEffect(() => {
    const id = route.id;
    if (created.current && created.current === id) return;
    created.current = null;
    setQuickReplies([]);
    setLastReply(null);
    setError(null);
    if (!id) {
      setInfo(null);
      setMessages([]);
      setItems([]);
      return;
    }
    let cancelled = false;
    Promise.all([api.session(id), api.messages(id)])
      .then(([session, found]) => {
        if (cancelled) return;
        setInfo(session);
        setMessages(found);
        setItems(toItems(found));
      })
      .catch((e: Error) => {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 404) {
          // The chat was deleted, for example by a database restore. Start fresh instead of a dead end.
          setNotice("That chat no longer exists, so you are in a new chat.");
          window.location.hash = "#/";
          return;
        }
        setError(`This chat could not be opened: ${e.message}`);
      });
    return () => { cancelled = true; };
  }, [route.id]);

  async function newSession() {
    // Spec 011: the button calls POST /sessions and keeps the id. The list shows it only after a message.
    setNotice(null);
    try {
      const { id } = await api.newSession();
      window.location.hash = `#/s/${id}`;
    } catch (e) {
      setError(`A new chat could not start: ${(e as Error).message}`);
    }
  }

  /** A click on a card adds a normal message, such as "I'll take Vegetarian Fusilli", and sends the recipe id. */
  function pick(card: Card) {
    send(words(info?.language).pick.replace("{title}", card.title), card.id);
  }

  async function send(text: string, recipeId?: number) {
    setError(null);
    setNotice(null);
    setQuickReplies([]);
    const key = `${Date.now()}`;
    setItems((prev) => [...prev, { key: `u${key}`, role: "user", content: text }]);
    setSending(true);
    try {
      let id = route.id;
      if (!id) {
        id = (await api.newSession()).id;
        created.current = id;
        window.location.hash = `#/s/${id}`;
      }
      let reply;
      try {
        reply = await api.chat(id, text, recipeId);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        // The chat no longer exists, so this message starts a new one. A picked card belonged to
        // the old chat, so the new chat gets only the text.
        id = (await api.newSession()).id;
        created.current = id;
        window.location.hash = `#/s/${id}`;
        setInfo(null);
        setMessages([]);
        setItems([{ key: `u${key}`, role: "user", content: text }]);
        setNotice("That chat no longer exists, so your message started a new chat.");
        reply = await api.chat(id, text);
      }
      setItems((prev) => [...prev, {
        key: `a${key}`, role: "assistant", content: reply.reply, kind: reply.kind,
        cards: reply.cards ?? undefined, compared: reply.compared ?? undefined, recipe: reply.recipe,
      }]);
      setInfo((prev) => ({ id: id as string, title: prev?.title ?? text, language: reply.language }));
      setQuickReplies(reply.quick_replies);
      setLastReply({ kind: reply.kind, language: reply.language, steps: reply.steps });
      api.messages(id).then(setMessages).catch(() => undefined);
      refreshSessions();
    } catch (e) {
      setError(`The message was not sent: ${(e as Error).message}`);
    } finally {
      setSending(false);
    }
  }

  // Every recipe returned in this chat, once each, for Insights.
  const recipes = useMemo(() => {
    const seen = new Map<number, Card>();
    items.forEach((item) => item.cards?.forEach((c) => seen.has(c.id) || seen.set(c.id, c)));
    return [...seen.values()];
  }, [items]);

  const language = info?.language ?? null;

  return (
    <div className="app">
      <Sidebar sessions={sessions} currentId={route.id} onTrace={route.screen === "trace"} />
      {route.screen === "trace" ? (
        <TraceScreen sessionId={route.id} messages={messages} />
      ) : (
        <>
          <main className="chat-main">
            <header className="chat-header">
              <div className="stack-6">
                <h1 className="page-title">{info?.title ?? "New session"}</h1>
                {language ? (
                  <span className="language-pill detected"><Check size={13} />{LANGUAGE_NAMES[language] ?? language}, detected automatically</span>
                ) : (
                  <span className="language-pill"><Globe size={13} />Language is detected from your first message</span>
                )}
              </div>
              <div className="header-actions">
                {route.id && <span className="mono small muted">Session {route.id.slice(0, 8)}</span>}
                <button type="button" className="button-primary" onClick={newSession}><Plus />New session</button>
              </div>
            </header>
            <Conversation items={items} language={language} quickReplies={quickReplies}
              sending={sending} error={error} notice={notice} onSend={send} onPick={pick} />
          </main>
          <Insights sessionId={route.id} language={language} recipes={recipes} lastReply={lastReply} />
        </>
      )}
    </div>
  );
}
