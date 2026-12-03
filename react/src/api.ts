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
}

const BASE = "/api";

/** An error answer from the API. The status tells, for example, that a chat no longer exists (404). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(BASE + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    let detail = `The API answered ${response.status}.`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // The body was not JSON. The status is enough.
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  newSession: () => call<{ id: string }>("/sessions", { method: "POST" }),
  sessions: () => call<SessionItem[]>("/sessions"),
  session: (id: string) => call<SessionInfo>(`/sessions/${id}`),
  messages: (id: string) => call<Message[]>(`/sessions/${id}/messages`),
  /** recipeId is the card the person clicked. The API then picks it without reading the message. */
  chat: (sessionId: string, message: string, recipeId?: number) =>
    call<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, message, ...(recipeId !== undefined ? { recipe_id: recipeId } : {}) }),
    }),
};
