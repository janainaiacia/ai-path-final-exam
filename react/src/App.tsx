import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Card, type Fact, type LongTermMemory, type Message, type SessionInfo, type SessionItem, type StepEvent } from "./api";
import { Conversation, type ChatItem } from "./components/Conversation";
import { Check, Globe, Plus } from "./components/icons";
import { Insights, type ChatContext, type LastReply } from "./components/Insights";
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
  // Spec 012: long-term memory is the same in every chat. "learned" are the facts from the last message.
  const [memory, setMemory] = useState<LongTermMemory | null>(null);
  const [learned, setLearned] = useState<number[]>([]);
  // The chats with a message on its way, by id. "new" is a chat whose id is not known yet.
  // Each chat has its own: a reply that is still running in one chat does not block another one.
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  // Spec 015: the steps that finished for each message on its way, by the same key as pending.
  const [progress, setProgress] = useState<Record<string, StepEvent[]>>({});
  const [error, setError] = useState<string | null>(null);
  // A short note that is not an error, such as "that chat no longer exists".
  const [notice, setNotice] = useState<string | null>(null);
  // A chat this screen just created has nothing to load: its first message is on its way.
  const created = useRef<string | null>(null);
  // The chat on screen now. A reply checks it when it arrives, after the person may have switched chats.
  // It changes only with the address, never on a redraw, so a reply on its way cannot see a stale value.
  const current = useRef<string | null>(route.id);

  const markPending = (key: string, on: boolean) => {
    setPending((prev) => {
      const next = new Set(prev);
      if (on) next.add(key);
      else next.delete(key);
      return next;
    });
    setProgress((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };

  useEffect(() => {
    const onHash = () => {
      const next = parseRoute(window.location.hash);
      current.current = next.id;
      setRoute(next);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshSessions = useCallback(() => {
    api.sessions().then(setSessions).catch(() => setSessions([]));
  }, []);

  useEffect(refreshSessions, [refreshSessions]);

  const refreshMemory = useCallback(() => {
    api.memory()
      .then((m) => setMemory({ facts: m?.facts ?? [], picks: m?.picks ?? [], rules: m?.rules ?? [] }))
      .catch(() => setMemory(null));
  }, []);

  useEffect(refreshMemory, [refreshMemory]);

  // Open the chat of the route: its language, its messages, and its cards.
  useEffect(() => {
    const id = route.id;
    if (created.current && created.current === id) return;
    created.current = null;
    setQuickReplies([]);
    setLastReply(null);
    setLearned([]);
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

  /** Move the screen to a chat this screen just created, but only if the person is still on the chat it came from. */
  function follow(from: string | null, to: string) {
    if (current.current !== from) return;
    created.current = to;
    current.current = to;
    window.location.hash = `#/s/${to}`;
  }

  async function send(text: string, recipeId?: number) {
    setError(null);
    setNotice(null);
    setQuickReplies([]);
    const key = `${Date.now()}`;
    setItems((prev) => [...prev, { key: `u${key}`, role: "user", content: text }]);
    let id = route.id;
    let pendingKey = id ?? "new";
    markPending(pendingKey, true);
    const switchTo = (next: string) => {
      markPending(pendingKey, false);
      pendingKey = next;
      markPending(next, true);
    };
    // Each step goes to the chat the message belongs to, also after the person switched chats.
    const onStep = (step: StepEvent) =>
      setProgress((prev) => ({ ...prev, [pendingKey]: [...(prev[pendingKey] ?? []), step] }));
    try {
      if (!id) {
        const fresh = (await api.newSession()).id;
        switchTo(fresh);
        follow(null, fresh);
        id = fresh;
      }
      let reply;
      try {
        reply = await api.chat(id, text, recipeId, onStep);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        // The chat no longer exists, so this message starts a new one. A picked card belonged to
        // the old chat, so the new chat gets only the text.
        const fresh = (await api.newSession()).id;
        const here = current.current === id;
        switchTo(fresh);
        follow(id, fresh);
        id = fresh;
        if (here) {
          setInfo(null);
          setMessages([]);
          setItems([{ key: `u${key}`, role: "user", content: text }]);
          setNotice("That chat no longer exists, so your message started a new chat.");
        }
        reply = await api.chat(id, text, undefined, onStep);
      }
      refreshSessions();
      // Long-term memory is the same in every chat, so it changes even when the person switched chats.
      refreshMemory();
      // The reply is saved to its own chat. If the person switched chats meanwhile, the screen
      // does not show it in the other chat. It shows up when they open its chat again.
      if (current.current !== id) return;
      setItems((prev) => [...prev, {
        key: `a${key}`, role: "assistant", content: reply.reply, kind: reply.kind,
        cards: reply.cards ?? undefined, compared: reply.compared ?? undefined, recipe: reply.recipe,
      }]);
      setInfo((prev) => ({ id: id as string, title: prev?.title ?? text, language: reply.language, meal_rules: reply.meal_rules ?? [] }));
      setLearned(reply.learned ?? []);
      setQuickReplies(reply.quick_replies);
      setLastReply({ kind: reply.kind, language: reply.language, steps: reply.steps });
      const chatId = id;
      api.messages(chatId).then((found) => current.current === chatId && setMessages(found)).catch(() => undefined);
    } catch (e) {
      if (current.current === id || (id === null && current.current === null)) {
        setError(`The message was not sent: ${(e as Error).message}`);
      }
    } finally {
      markPending(pendingKey, false);
    }
  }

  const sending = pending.has(route.id ?? "new");

  /** The remove button on a badge deletes that one fact. */
  function removeFact(fact: Fact) {
    api.removeFact(fact.id)
      .then(refreshMemory)
      .catch((e: Error) => setError(`${fact.value} was not removed: ${e.message}`));
  }

  /** "Clear preferences" deletes every avoid, diet, and prefer. The picked dishes and the chats stay. */
  function clearPreferences() {
    if (!window.confirm("Clear every avoid, diet, and prefer? Your picked dishes and your chats stay.")) return;
    api.clearPreferences()
      .then(() => { setLearned([]); refreshMemory(); })
      .catch((e: Error) => setError(`The preferences were not cleared: ${e.message}`));
  }

  // Context: what belongs to the open chat only (spec 012).
  const context = useMemo<ChatContext>(() => {
    // The latest list of cards on screen. "The second one" is position 2 here.
    const onScreen: Card[] = [...items].reverse().find((item) => item.cards && item.cards.length > 0)?.cards ?? [];
    // The messages since the latest "new" request: the ones the model reads (spec 007).
    let start = 0;
    items.forEach((item, i) => {
      if (item.kind === "new") start = item.role === "assistant" ? Math.max(0, i - 1) : i;
    });
    return { mealRules: info?.meal_rules ?? [], onScreen, recentMessages: items.length - start };
  }, [items, info]);

  const language = info?.language ?? null;

  return (
    <div className="app">
      <Sidebar sessions={sessions} currentId={route.id} onTrace={route.screen === "trace"} />
      {route.screen === "trace" ? (
        <TraceScreen sessionId={route.id} messages={messages} language={info?.language} />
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
              sending={sending} progress={progress[route.id ?? "new"]} error={error} notice={notice} onSend={send} onPick={pick} />
          </main>
          <Insights sessionId={route.id} context={context} memory={memory} learned={learned}
            onRemove={removeFact} onClear={clearPreferences} lastReply={lastReply} />
        </>
      )}
    </div>
  );
}
