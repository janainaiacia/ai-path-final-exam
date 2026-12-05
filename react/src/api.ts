// The chat API from specs 006, 009 and 010. The screen talks only to this API.

export type Kind = "new" | "refine" | "compare" | "confirm" | "other";

export interface Step {
  name: string;
  kind: string;
  latency_ms: number;
  tokens: number;
  model: string | null;
  cost: number;
}

/** A short card. The numbers are estimated by AI. A recipe with no estimate has null, never 0. */
export interface Card {
  position: number;
  id: number;
  title: string;
  minutes: number | null;
  calories: number | null;
  carbs_g: number | null;
}

export interface Compared {
  id: number;
  title: string;
  minutes: number | null;
  calories: number | null;
  carbs_g: number | null;
}

export interface Estimate {
  total_minutes: number;
  prep_minutes: number | null;
  cook_minutes: number | null;
  servings: number;
  calories: number;
  carbs_g: number;
  protein_g: number;
  fat_g: number;
}

export interface Recipe {
  id: number;
  title: string;
  ingredients: string[];
  steps: string[];
  notes: string[];
  estimate: Estimate | null;
  language: string;
  /** Where the picture of the dish is, such as /recipes/123/image (spec 013). Empty when it has none. */
  image?: string | null;
}

export interface ChatResponse {
  reply: string;
  kind: Kind;
  language: string;
  quick_replies: string[];
  steps: Step[];
  cards: Card[] | null;
  compared: Compared[] | null;
  recipe: Recipe | null;
  /** The rules of this meal after this message, such as "No mushrooms" (spec 012). */
  meal_rules?: string[];
  /** The ids of the long-term facts learned from this message. Insights marks them "new". */
  learned?: number[];
}

/** One fact about the person in long-term memory (spec 012). */
export interface Fact {
  id: number;
  kind: "language" | "prefer" | "avoid" | "diet";
  value: string;
  other_names: string[];
  created_at: string;
}

/** One dish the person picked, from episodic memory. */
export interface Pick {
  recipe_id: number;
  title: string;
  picked_at: string;
}

/** What a new chat can still see. The same in every chat. */
export interface LongTermMemory {
  facts: Fact[];
  picks: Pick[];
  /** Procedural memory: the short rules in the code. */
  rules: string[];
}

export interface SessionItem {
  id: string;
  title: string;
  last_message_at: string;
}

export interface SessionInfo {
  id: string;
  title: string | null;
  language: string | null;
  /** The rules of this meal of this chat (spec 012). */
  meal_rules?: string[];
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  kind: Kind | null;
  created_at: string;
  cards: Card[];
  /** For a pick: the full recipe again. */
  recipe?: Recipe | null;
  /** For a compare: the recipes side by side again. */
  compared?: Compared[] | null;
  /** For a reply: the id of its trace on Langfuse (spec 014). Empty when traces were off. */
  trace_id?: string | null;
}

/** One check or one judge question of a turn (spec 016), as Langfuse keeps it on the trace. */
export interface Score {
  /** Such as "check: rules" or "judge: answered". */
  name: string;
  /** A check: 1 for pass, 0 for fail. A judge question: 1 to 5. */
  value: number;
  /** What the check found, or the judge's short reason. */
  comment?: string | null;
}

/** One turn on Langfuse: the time of the whole turn, and all its tokens and cost (spec 014). */
export interface TurnTotals {
  trace_id: string;
  latency_ms: number;
  tokens: number;
  cost: number;
  /** The five checks and the three judge scores (spec 016). Empty until they arrive. */
  scores?: Score[];
}

/** One step of a turn. Only the name, the time, the tokens and the cost: never the text sent to a model. */
export interface TraceStep {
  name: string;
  kind: string;
  /** 0 for a node of the graph, 1 for a step inside it, and so on. */
  depth: number;
  /** When the step started, from the start of the turn. */
  start_ms: number;
  latency_ms: number;
  tokens: number;
  cost: number;
  model: string | null;
}

export interface TurnTrace extends TurnTotals {
  steps: TraceStep[];
}

const BASE = "/api";

/** The address the browser loads a picture from, such as /api/recipes/123/image. */
export function pictureUrl(path: string): string {
  return BASE + path;
}

/** An error answer from the API. The status tells, for example, that a chat no longer exists (404). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

/** The error of an answer that is not OK, with the API's own words when it sent them. */
async function apiError(response: Response): Promise<ApiError> {
  let detail = `The API answered ${response.status}.`;
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") detail = body.detail;
  } catch {
    // The body was not JSON. The status is enough.
  }
  return new ApiError(detail, response.status);
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(BASE + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw await apiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** One node of the graph that finished (spec 015). language is the session language once it is known. */
export interface StepEvent {
  node: string;
  language: string | null;
}

type StreamEvent =
  | ({ type: "step" } & StepEvent)
  | { type: "reply"; reply: ChatResponse }
  | { type: "error"; detail: string };

/**
 * Spec 015: POST /chat/stream answers with one JSON object per line: a "step" each time a node of the
 * graph finishes, then the "reply". So the screen shows each step while the message runs.
 * The screen stops reading at the reply line.
 */
async function chatStream(body: object, onStep?: (step: StepEvent) => void): Promise<ChatResponse> {
  const response = await fetch(BASE + "/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await apiError(response);
  let reply: ChatResponse | null = null;
  const read = (line: string) => {
    if (!line.trim()) return;
    const event = JSON.parse(line) as StreamEvent;
    if (event.type === "step") onStep?.({ node: event.node, language: event.language });
    else if (event.type === "reply") reply = event.reply;
    else throw new ApiError(event.detail, 500);
  };
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end: number;
    while ((end = buffer.indexOf("\n")) >= 0) {
      read(buffer.slice(0, end));
      buffer = buffer.slice(end + 1);
    }
    // Spec 016: after the reply the API runs the checks before the answer ends. The screen does not wait.
    if (reply) {
      reader.cancel().catch(() => undefined);
      return reply;
    }
  }
  read(buffer + decoder.decode());
  if (!reply) throw new ApiError("The answer ended before the reply.", 502);
  return reply;
}

export const api = {
  newSession: () => call<{ id: string }>("/sessions", { method: "POST" }),
  sessions: () => call<SessionItem[]>("/sessions"),
  session: (id: string) => call<SessionInfo>(`/sessions/${id}`),
  messages: (id: string) => call<Message[]>(`/sessions/${id}/messages`),
  memory: () => call<LongTermMemory>("/memory"),
  /** The totals of each turn of a chat, read from Langfuse. */
  sessionTrace: (id: string) => call<{ turns: TurnTotals[] }>(`/sessions/${id}/trace`),
  /** What ran for one message, read from Langfuse with its trace id. */
  turnTrace: (id: string, traceId: string) => call<TurnTrace>(`/sessions/${id}/trace/${traceId}`),
  /** The remove button on a badge: deletes that one fact. */
  removeFact: (id: number) => call<void>(`/memory/facts/${id}`, { method: "DELETE" }),
  /** "Clear preferences": every prefer, avoid, and diet. The picked dishes stay. */
  clearPreferences: () => call<void>("/memory/facts", { method: "DELETE" }),
  /**
   * recipeId is the card the person clicked. The API then picks it without reading the message.
   * onStep hears each step of the graph when it finishes (spec 015).
   */
  chat: (sessionId: string, message: string, recipeId?: number, onStep?: (step: StepEvent) => void) =>
    chatStream({ session_id: sessionId, message, ...(recipeId !== undefined ? { recipe_id: recipeId } : {}) }, onStep),
};
