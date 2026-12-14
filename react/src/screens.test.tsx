// Spec 011: the screens, with a fake API. No real model is called.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App, { parseRoute } from "./App";
import { api, type ChatResponse, type Message, type Recipe, type Score } from "./api";
import { RecipeCard } from "./components/RecipeCards";
import { FullRecipe } from "./components/FullRecipe";
import { Comparison } from "./components/Comparison";
import { CHECK_POLL_MS, TraceScreen, turnsOf } from "./components/TraceScreen";
import { cost, latency } from "./format";
import { words } from "./words";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const RECIPE: Recipe = {
  id: 872224, title: "Lasaña de calabacín en sartén", language: "es",
  ingredients: ["2 calabacines medianos en rodajas", "1 huevo"],
  steps: ["Dora el calabacín en mantequilla.", "Cubre con la mozzarella."],
  notes: [],
  estimate: { total_minutes: 35, prep_minutes: 15, cook_minutes: 20, servings: 6, calories: 320, carbs_g: 5, protein_g: 16, fat_g: 17 },
};

describe("the word list (spec 010)", () => {
  it("has the same words in every language, and English for any other one", () => {
    expect(Object.keys(words("es"))).toEqual(Object.keys(words("en")));
    expect(Object.keys(words("pt"))).toEqual(Object.keys(words("en")));
    expect(words("fr").ingredients).toBe("Ingredients");
    expect(words("es").ingredients).toBe("Ingredientes");
  });
});

describe("the short card", () => {
  it("shows the estimate with its label", () => {
    render(<RecipeCard language="es" card={{ position: 1, id: 1, title: "Pizza baja en carbohidratos", minutes: 55, calories: 700, carbs_g: 16 }} />);
    expect(screen.getByText("Opción 1")).toBeTruthy();
    expect(screen.getByText("55 min")).toBeTruthy();
    expect(screen.getByText("16 g carbohidratos")).toBeTruthy();
    expect(screen.getByText("Estimado por IA · por porción")).toBeTruthy();
  });

  it("says that time and nutrition are not available, and shows no zero", () => {
    const { container } = render(<RecipeCard language="en" card={{ position: 2, id: 2, title: "Plain", minutes: null, calories: null, carbs_g: null }} />);
    expect(screen.getByText("Time and nutrition are not available.")).toBeTruthy();
    expect(container.textContent).not.toMatch(/\b0\b|min/);
  });
});

describe("the full recipe", () => {
  it("shows the whole estimate, the prep and cook split, and numbered steps in the person's language", () => {
    render(<FullRecipe recipe={RECIPE} />);
    for (const text of ["Tu receta", "Ingredientes", "Pasos", "Preparación", "Cocción", "15 min", "20 min", "320 kcal", "5 g", "16 g", "17 g"]) {
      expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    }
    const steps = screen.getByText("Dora el calabacín en mantequilla.").closest("ol")!;
    expect(within(steps).getByText("1")).toBeTruthy();
    expect(within(steps).getByText("2")).toBeTruthy();
    expect(screen.queryByText("Notas")).toBeNull();
  });

  it("says in the chat language that the recipe is in English when the translation failed (spec 015)", () => {
    render(<FullRecipe recipe={{ ...RECIPE, language: "en" }} chatLanguage="es" />);
    expect(screen.getByRole("note").textContent).toBe("La traducción no está disponible ahora, así que la receta está en inglés.");
    cleanup();
    render(<FullRecipe recipe={RECIPE} chatLanguage="es" />);
    expect(screen.queryByRole("note")).toBeNull();
    cleanup();
    render(<FullRecipe recipe={{ ...RECIPE, language: "en" }} chatLanguage="en" />);
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("shows only the total when the split was dropped, and the notes when there are notes", () => {
    render(<FullRecipe recipe={{ ...RECIPE, language: "en", notes: ["Can also use thighs."],
      estimate: { ...RECIPE.estimate!, prep_minutes: null, cook_minutes: null } }} />);
    expect(screen.queryByText("Prep")).toBeNull();
    expect(screen.getByText("Notes")).toBeTruthy();
    expect(screen.getByText("Can also use thighs.")).toBeTruthy();
  });

  it("shows the picture of the dish beside the title, in the person's language (spec 013)", () => {
    render(<FullRecipe recipe={{ ...RECIPE, image: "/recipes/872224/image" }} />);
    const picture = screen.getByRole("img", { name: "Imagen de Lasaña de calabacín en sartén generada por IA" });
    expect(picture.getAttribute("src")).toBe("/api/recipes/872224/image");
  });

  it("shows no picture and no empty box when the recipe has no picture", () => {
    render(<FullRecipe recipe={RECIPE} />);
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("says that time and nutrition are not available when there is no estimate", () => {
    render(<FullRecipe recipe={{ ...RECIPE, language: "pt", estimate: null }} />);
    expect(screen.getByText("Tempo e nutrição não estão disponíveis.")).toBeTruthy();
    expect(screen.queryByText("Calorias")).toBeNull();
  });
});

describe("the comparison", () => {
  it("shows minutes, carbs and calories side by side, and a recipe with no estimate says so", () => {
    render(<Comparison language="en" rows={[
      { id: 1, title: "Fast", minutes: 25, calories: 300, carbs_g: 10 },
      { id: 2, title: "Unknown", minutes: null, calories: null, carbs_g: null },
    ]} />);
    const fast = screen.getByText("Fast").closest("tr")!;
    expect(within(fast).getByText("25")).toBeTruthy();
    expect(within(fast).getByText("10 g")).toBeTruthy();
    expect(within(fast).getByText("300")).toBeTruthy();
    const unknown = screen.getByText("Unknown").closest("tr")!;
    expect(within(unknown).getByText("Time and nutrition are not available.")).toBeTruthy();
  });
});

describe("small parts", () => {
  it("reads the route from the address", () => {
    const id = "ea5417b1-8f9c-4412-91ce-947a3868381a";
    expect(parseRoute("")).toEqual({ screen: "chat", id: null });
    expect(parseRoute(`#/s/${id}`)).toEqual({ screen: "chat", id });
    expect(parseRoute(`#/s/${id}/trace`)).toEqual({ screen: "trace", id });
  });

  it("formats the numbers of the last reply", () => {
    expect(latency(850)).toBe("850 ms");
    expect(latency(8712)).toBe("8.7 s");
    expect(cost(0.00041234)).toBe("$0.00041");
    expect(cost(0.0234)).toBe("$0.023");
  });
});

// ---------- The whole app, with a fake API ----------

const SESSION = "ea5417b1-8f9c-4412-91ce-947a3868381a";

/** The answer of POST /chat/stream (spec 015): a line for each finished node, then the reply. */
function streamed(reply: unknown, nodes: string[] = [], language: string | null = null): Response {
  const lines = [...nodes.map((node) => ({ type: "step", node, language })), { type: "reply", reply }];
  return new Response(lines.map((l) => JSON.stringify(l)).join("\n") + "\n",
    { status: 200, headers: { "Content-Type": "application/x-ndjson" } });
}

function fakeApi(replies: ChatResponse[]) {
  const sent: { path: string; body?: unknown }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    sent.push({ path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (path === "/sessions" && init?.method === "POST") return json({ id: SESSION });
    if (path === "/sessions") return json([]);
    if (path === `/sessions/${SESSION}`) return json({ id: SESSION, title: null, language: null });
    if (path === `/sessions/${SESSION}/messages`) return json([]);
    if (path === "/chat/stream") return streamed(replies.shift());
    if (path === "/memory") return json({ facts: [], picks: [], rules: ["Reply in the language of the chat"] });
    return new Response("{}", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return sent;
}

const STEPS = [
  { name: "read the message", kind: "model call", latency_ms: 2200, tokens: 1500, model: "deepseek/deepseek-v4.1-flash", cost: 0.0001 },
  { name: "search recipes", kind: "MCP tool", latency_ms: 900, tokens: 0, model: null, cost: 0 },
  { name: "write the reply", kind: "model call", latency_ms: 2800, tokens: 900, model: "deepseek/deepseek-v4.1-flash", cost: 0.0002 },
];

describe("the app", () => {
  it("starts a chat from a starter prompt, shows the cards, and fills Insights with real numbers", async () => {
    const sent = fakeApi([{
      reply: "Aquí tienes tres cenas.", kind: "new", language: "es", quick_replies: ["¿Algo más rápido?", "La segunda"],
      steps: STEPS, compared: null, recipe: null,
      cards: [
        { position: 1, id: 1, title: "Pizza baja en carbohidratos", minutes: 55, calories: 700, carbs_g: 16 },
        { position: 2, id: 2, title: "Italiano fácil", minutes: 180, calories: 445, carbs_g: 10 },
      ],
    }]);
    render(<App />);
    // Insights is a view for the developer: it starts closed, and its button opens it.
    expect(screen.queryByRole("complementary", { name: "Insights" })).toBeNull();
    fireEvent.click(screen.getByLabelText("Show insights"));
    expect(screen.getByText("What would you like to eat today?")).toBeTruthy();
    expect(screen.getByPlaceholderText("Tell me what you’d like to eat, compare options or pick a recipe…")).toBeTruthy();
    expect(screen.getByText("No reply yet. Time, tokens, cost and models show up after a reply.")).toBeTruthy();

    fireEvent.click(screen.getByText("Una cena vegana en 20 minutos"));
    await screen.findByText("Aquí tienes tres cenas.");

    // The first message created the session, then went to POST /chat with that id.
    expect(sent.find((s) => s.path === "/chat/stream")?.body).toEqual({ session_id: SESSION, message: "Una cena vegana en 20 minutos" });
    expect(screen.getAllByText("Pizza baja en carbohidratos").length).toBeGreaterThan(0);
    expect(screen.getByText("Español, detected automatically")).toBeTruthy();
    expect(screen.getByText("¿Algo más rápido?")).toBeTruthy();
    // The text box under the chat follows the chat language too.
    expect(screen.getByPlaceholderText("Dime qué te gustaría comer, compara opciones o elige una receta…")).toBeTruthy();

    const insights = screen.getByRole("complementary", { name: "Insights" });
    expect(within(insights).getByText("5.9 s")).toBeTruthy();
    expect(within(insights).getByText("2,400")).toBeTruthy();
    expect(within(insights).getByText("$0.0003")).toBeTruthy();
    expect(within(insights).getByText("Recipes on screen · 2")).toBeTruthy();
    expect(within(insights).getByText("es / new")).toBeTruthy();
    // The model shows once, under the steps, and each step shows its time.
    expect(within(insights).getAllByText("deepseek/deepseek-v4.1-flash")).toHaveLength(1);
    expect(within(insights).getByText("2.2 s")).toBeTruthy();
  });

  it("sends a quick reply as the next message and shows the comparison of a compare turn", async () => {
    const sent = fakeApi([
      { reply: "Aquí.", kind: "new", language: "es", quick_replies: ["¿Cuál tiene menos carbohidratos?"], steps: STEPS,
        compared: null, recipe: null, cards: [{ position: 1, id: 1, title: "Pizza", minutes: 55, calories: 700, carbs_g: 16 }] },
      { reply: "La pizza.", kind: "compare", language: "es", quick_replies: [], steps: STEPS, cards: null, recipe: null,
        compared: [{ id: 1, title: "Pizza", minutes: 55, calories: 700, carbs_g: 16 }] },
    ]);
    render(<App />);
    fireEvent.click(screen.getByText("A low-carb Italian dinner"));
    fireEvent.click(await screen.findByText("¿Cuál tiene menos carbohidratos?"));
    await screen.findByText("La pizza.");
    expect(sent.filter((s) => s.path === "/chat/stream").map((s) => (s.body as { message: string }).message))
      .toEqual(["A low-carb Italian dinner", "¿Cuál tiene menos carbohidratos?"]);
    expect(screen.getByText("Comparación")).toBeTruthy();
  });

  it("shows the full recipe on a confirm turn", async () => {
    fakeApi([{ reply: "¡Buena elección!", kind: "confirm", language: "es", quick_replies: [], steps: STEPS,
      cards: null, compared: null, recipe: RECIPE }]);
    render(<App />);
    fireEvent.change(screen.getByLabelText("Message TastyAI"), { target: { value: "La segunda" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await screen.findByText("¡Buena elección!");
    expect(screen.getByText("Lasaña de calabacín en sartén")).toBeTruthy();
    expect(screen.getByText("Tu receta")).toBeTruthy();
  });

  it("shows each step in the chat language while the message runs, then the reply (spec 015)", async () => {
    const encoder = new TextEncoder();
    let stream!: ReadableStreamDefaultController<Uint8Array>;
    const send = (event: unknown) => stream.enqueue(encoder.encode(JSON.stringify(event) + "\n"));
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
      if (path === "/sessions" && init?.method === "POST") return json({ id: SESSION });
      if (path === "/chat/stream") {
        return new Response(new ReadableStream<Uint8Array>({ start: (c) => { stream = c; } }),
          { status: 200, headers: { "Content-Type": "application/x-ndjson" } });
      }
      if (path === "/memory") return json({ facts: [], picks: [], rules: [] });
      return json(path === "/sessions" || path.endsWith("/messages") ? [] : { id: SESSION, title: null, language: null });
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Message TastyAI"), { target: { value: "Una cena italiana" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await waitFor(() => expect(stream).toBeTruthy());

    // Before "read the message", the language is not known: only dots, no words.
    send({ type: "step", node: "load person's memory", language: null });
    await screen.findByLabelText("…");
    expect(screen.queryByText(/thinking|pensando/)).toBeNull();
    // After "read the message", the language is known. "load person's memory" is not shown.
    send({ type: "step", node: "read the message", language: "es" });
    send({ type: "step", node: "search", language: "es" });
    const steps = await screen.findByLabelText("Steps so far");
    await waitFor(() => expect(within(steps).getAllByRole("listitem").map((li) => li.textContent))
      .toEqual(["Leyendo tu mensaje", "Buscando recetas"]));
    expect(screen.getByText("TastyAI está pensando…")).toBeTruthy();
    // The recipe agent and its tools share one name, shown once.
    for (const node of ["recipe agent", "use the tools", "recipe agent"]) send({ type: "step", node, language: "es" });
    await waitFor(() => expect(within(steps).getAllByRole("listitem")).toHaveLength(3));

    send({ type: "reply", reply: { reply: "Aquí tienes.", kind: "new", language: "es", quick_replies: [], steps: STEPS,
      cards: null, compared: null, recipe: null } });
    stream.close();
    await screen.findByText("Aquí tienes.");
    expect(screen.queryByLabelText("Steps so far")).toBeNull();
  });

  it("shows the error when the turn breaks on the way", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
      if (url === "/api/chat/stream") {
        return new Response(JSON.stringify({ type: "error", detail: "The message could not be answered. Please try again." }) + "\n",
          { status: 200 });
      }
      if (url === "/api/sessions" && init?.method === "POST") return json({ id: SESSION });
      return json(url === "/api/sessions" || url.endsWith("/messages") ? [] : { id: SESSION, title: null, language: null });
    }));
    render(<App />);
    fireEvent.click(screen.getByText("A low-carb Italian dinner"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("The message could not be answered"));
  });

  it("shows an error when the API fails, and keeps the message on screen", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/sessions" && !init?.method) return new Response("[]", { status: 200 });
      return new Response(JSON.stringify({ detail: "The chat model is not available." }), { status: 503 });
    }));
    render(<App />);
    fireEvent.click(screen.getByText("A low-carb Italian dinner"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("The message was not sent"));
    expect(screen.getByText("A low-carb Italian dinner")).toBeTruthy();
  });
});

describe("picking a card", () => {
  it("adds a message in the chat language and sends the recipe id", async () => {
    const sent = fakeApi([
      { reply: "Aquí tienes tres cenas.", kind: "new", language: "es", quick_replies: [], steps: STEPS, compared: null, recipe: null,
        cards: [{ position: 1, id: 1, title: "Pizza", minutes: 55, calories: 700, carbs_g: 16 },
                { position: 2, id: 872224, title: "Lasaña de calabacín en sartén", minutes: 35, calories: 320, carbs_g: 5 }] },
      { reply: "¡Buena elección!", kind: "confirm", language: "es", quick_replies: [], steps: STEPS, cards: null, compared: null, recipe: RECIPE },
    ]);
    render(<App />);
    fireEvent.click(screen.getByText("Una cena vegana en 20 minutos"));
    await screen.findByText("Aquí tienes tres cenas.");
    // The session language comes from the reply, so the button speaks Spanish.
    fireEvent.click(screen.getAllByRole("button", { name: "Elegir esta receta" })[1]);
    await screen.findByText("¡Buena elección!");
    expect(sent.filter((s) => s.path === "/chat/stream").at(-1)?.body)
      .toEqual({ session_id: SESSION, message: "Me quedo con Lasaña de calabacín en sartén", recipe_id: 872224 });
    expect(screen.getByText("Me quedo con Lasaña de calabacín en sartén")).toBeTruthy();
    expect(screen.getByText("Tu receta")).toBeTruthy();
  });

  it("a card without onPick has no button", () => {
    render(<RecipeCard language="en" card={{ position: 1, id: 1, title: "Plain", minutes: 10, calories: 100, carbs_g: 5 }} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("a chat that no longer exists", () => {
  const OLD = "11111111-2222-3333-4444-555555555555";
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

  it("starts a new chat with the message instead of losing it", async () => {
    const chats: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/sessions" && init?.method === "POST") return json({ id: SESSION });
      if (path === "/sessions") return json([]);
      if (path === `/sessions/${OLD}`) return json({ id: OLD, title: "Old", language: "pt" });
      if (path.endsWith("/messages")) return json([]);
      if (path === "/chat/stream") {
        const body = JSON.parse(init!.body as string);
        chats.push(body);
        if (body.session_id === OLD) return json({ detail: "Session not found. Start one with POST /sessions." }, 404);
        return streamed({ reply: "Claro, aqui estão outras.", kind: "new", language: "pt", quick_replies: [], steps: STEPS,
          cards: null, compared: null, recipe: null });
      }
      return json({}, 404);
    }));
    window.location.hash = `#/s/${OLD}`;
    render(<App />);
    await screen.findByText("Old");
    fireEvent.change(screen.getByLabelText("Message TastyAI"), { target: { value: "poderia me dar outras sugestões" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await screen.findByText("Claro, aqui estão outras.");
    expect(chats).toEqual([
      { session_id: OLD, message: "poderia me dar outras sugestões" },
      { session_id: SESSION, message: "poderia me dar outras sugestões" },
    ]);
    expect(window.location.hash).toBe(`#/s/${SESSION}`);
    expect(screen.getByRole("status").textContent).toContain("That chat no longer exists");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("opening a deleted chat goes to a new chat with a note", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      url === "/api/sessions" ? json([]) : json({ detail: "Session not found." }, 404)));
    window.location.hash = `#/s/${OLD}`;
    render(<App />);
    await waitFor(() => expect(window.location.hash).toBe("#/"));
    expect(screen.getByRole("status").textContent).toContain("That chat no longer exists");
    expect(screen.getByText("What would you like to eat today?")).toBeTruthy();
  });
});

describe("opening an old chat", () => {
  it("shows its comparison and its full recipe again", async () => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/sessions") return json([]);
      if (path === `/sessions/${SESSION}`) return json({ id: SESSION, title: "Cena", language: "es" });
      if (path === `/sessions/${SESSION}/messages`) return json([
        { id: 1, role: "user", content: "¿Cuál es más rápida?", kind: "compare", created_at: "", cards: [] },
        { id: 2, role: "assistant", content: "La primera.", kind: null, created_at: "", cards: [], recipe: null,
          compared: [{ id: 1, title: "Pizza", minutes: 55, calories: 700, carbs_g: 16 }] },
        { id: 3, role: "user", content: "La segunda", kind: "confirm", created_at: "", cards: [] },
        { id: 4, role: "assistant", content: "¡Buena elección!", kind: null, created_at: "", cards: [], recipe: RECIPE, compared: null },
      ]);
      return json({});
    }));
    window.location.hash = `#/s/${SESSION}`;
    render(<App />);
    await screen.findByText("¡Buena elección!");
    expect(screen.getByText("Comparación")).toBeTruthy();
    expect(screen.getByText("Lasaña de calabacín en sartén")).toBeTruthy();
    expect(screen.getByText("Tu receta")).toBeTruthy();
  });
});

describe("switching chats while a reply is on its way", () => {
  it("keeps the reply in its own chat", async () => {
    const A = "aaaaaaaa-0000-0000-0000-000000000001";
    const B = "bbbbbbbb-0000-0000-0000-000000000002";
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    let answer: (r: Response) => void = () => undefined;
    let replySaved = false;
    const message = (id: number, role: "user" | "assistant", content: string) =>
      ({ id, role, content, kind: null, created_at: "", cards: [] });
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/sessions") return json([]);
      if (path === `/sessions/${A}`) return json({ id: A, title: "Chat A", language: "en" });
      if (path === `/sessions/${B}`) return json({ id: B, title: "Chat B", language: "en" });
      if (path === `/sessions/${A}/messages`)
        return json(replySaved ? [message(1, "user", "Pasta please"), message(2, "assistant", "Here is pasta for A.")] : []);
      if (path === `/sessions/${B}/messages`) return json([message(3, "user", "Soup please"), message(4, "assistant", "Soup for B.")]);
      if (path === "/chat/stream" && init?.method === "POST") return new Promise<Response>((resolve) => { answer = resolve; });
      return json({});
    }));

    window.location.hash = `#/s/${A}`;
    render(<App />);
    await screen.findByText("Chat A");
    fireEvent.change(screen.getByLabelText("Message TastyAI"), { target: { value: "Pasta please" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await screen.findByLabelText("…");

    // The person opens chat B before the reply of chat A arrives.
    window.location.hash = `#/s/${B}`;
    await screen.findByText("Soup for B.");
    expect(screen.queryByLabelText("…")).toBeNull();
    expect((screen.getByLabelText("Message TastyAI") as HTMLInputElement).disabled).toBe(false);

    replySaved = true;
    answer(streamed({ reply: "Here is pasta for A.", kind: "new", language: "en", quick_replies: ["Something faster?"],
      steps: STEPS, cards: null, compared: null, recipe: null }));
    await waitFor(() => expect(screen.queryByText("Here is pasta for A.")).toBeNull());
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText("Here is pasta for A.")).toBeNull();
    expect(screen.queryByText("Something faster?")).toBeNull();
    expect(screen.getByText("Soup for B.")).toBeTruthy();

    // Chat A shows its reply when it is opened again.
    window.location.hash = `#/s/${A}`;
    await screen.findByText("Here is pasta for A.");
  });
});

// ---------- Spec 012: memory ----------

describe("memory in Insights", () => {
  const A = "aaaaaaaa-0000-0000-0000-00000000000a";
  const B = "bbbbbbbb-0000-0000-0000-00000000000b";
  const json = (body: unknown, status = 200) =>
    new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const card = (id: number, title: string, position: number) => ({ position, id, title, minutes: 30, calories: 400, carbs_g: 20 });
  const fact = (id: number, kind: string, value: string, other_names: string[] = []) =>
    ({ id, kind, value, other_names, created_at: "2026-12-01T10:00:00Z" });

  function memoryApi() {
    let facts = [fact(1, "language", "es"), fact(2, "avoid", "shrimp", ["prawn", "scampi"]), fact(3, "diet", "vegetarian"),
      fact(4, "prefer", "spicy")];
    const picks = [{ recipe_id: 9, title: "Chicken Cacciatore", picked_at: "2026-11-20T19:00:00Z" }];
    const sent: { path: string; method: string }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      sent.push({ path, method });
      if (path === "/sessions") return json([]);
      if (path === "/memory") return json({ facts, picks, rules: ["Reply in the language of the chat", "Never relax an avoid or a diet"] });
      if (method === "DELETE" && path === "/memory/facts") {
        facts = facts.filter((f) => f.kind === "language");
        return json(null, 204);
      }
      if (method === "DELETE" && path.startsWith("/memory/facts/")) {
        facts = facts.filter((f) => f.id !== Number(path.split("/").pop()));
        return json(null, 204);
      }
      if (path === `/sessions/${A}`) return json({ id: A, title: "Chat A", language: "es", meal_rules: ["No mushrooms"] });
      if (path === `/sessions/${B}`) return json({ id: B, title: "Chat B", language: "es", meal_rules: ["Max 30 min"] });
      if (path === `/sessions/${A}/messages`) return json([
        { id: 1, role: "user", content: "Sin champiñones", kind: "new", created_at: "", cards: [] },
        { id: 2, role: "assistant", content: "Mira estas.", kind: null, created_at: "", cards: [card(1, "Pasta A", 1), card(2, "Sopa A", 2)] },
      ]);
      if (path === `/sessions/${B}/messages`) return json([
        { id: 3, role: "user", content: "Algo rápido", kind: "new", created_at: "", cards: [] },
        { id: 4, role: "assistant", content: "Rápidas.", kind: null, created_at: "", cards: [card(5, "Tacos B", 1)] },
        { id: 5, role: "user", content: "Gracias", kind: "other", created_at: "", cards: [] },
        { id: 6, role: "assistant", content: "¡De nada!", kind: null, created_at: "", cards: [] },
      ]);
      return json({}, 404);
    }));
    return sent;
  }

  const insights = () => screen.getByRole("complementary", { name: "Insights" });
  const part = (name: string) => within(insights()).getByRole("region", { name });

  it("shows the Context of the open chat, and the same long-term memory in another chat", async () => {
    memoryApi();
    window.location.hash = `#/s/${A}`;
    render(<App />);
    fireEvent.click(screen.getByLabelText("Show insights"));
    await screen.findByText("Mira estas.");
    expect(within(part("This chat")).getByText("No mushrooms")).toBeTruthy();
    expect(within(part("This chat")).getByText("Recipes on screen · 2")).toBeTruthy();
    const longTerm = await within(insights()).findByRole("region", { name: "Long-term" });
    await within(longTerm).findByText("shrimp");
    const before = longTerm.textContent;
    expect(before).toContain("also prawn, scampi");
    expect(before).toContain("vegetarian");
    expect(before).toContain("Chicken Cacciatore");
    expect(within(insights()).getByText("Never relax an avoid or a diet")).toBeTruthy();

    // The person opens chat B: Context shows chat B, long-term memory is the same.
    window.location.hash = `#/s/${B}`;
    await screen.findByText("¡De nada!");
    expect(within(part("This chat")).getByText("Max 30 min")).toBeTruthy();
    expect(within(part("This chat")).queryByText("No mushrooms")).toBeNull();
    expect(within(part("This chat")).getByText("Recipes on screen · 1")).toBeTruthy();
    expect(within(part("This chat")).getByText("Tacos B")).toBeTruthy();
    expect(within(part("This chat")).queryByText("Pasta A")).toBeNull();
    expect(within(part("This chat")).getByText("Recent messages · 4")).toBeTruthy();
    expect(part("Long-term").textContent).toBe(before);
  });

  it("removes one fact with its button, and clears every preference but keeps the picked dishes", async () => {
    const sent = memoryApi();
    vi.stubGlobal("confirm", vi.fn(() => true));
    window.location.hash = `#/s/${A}`;
    render(<App />);
    fireEvent.click(screen.getByLabelText("Show insights"));
    await within(insights()).findByText("spicy");

    fireEvent.click(within(insights()).getByLabelText("Remove spicy"));
    await waitFor(() => expect(within(insights()).queryByText("spicy")).toBeNull());
    expect(sent).toContainEqual({ path: "/memory/facts/4", method: "DELETE" });
    expect(within(insights()).getByText("shrimp")).toBeTruthy();

    fireEvent.click(within(insights()).getByText("Clear preferences"));
    await waitFor(() => expect(within(insights()).queryByText("shrimp")).toBeNull());
    expect(sent).toContainEqual({ path: "/memory/facts", method: "DELETE" });
    expect(within(insights()).queryByText("vegetarian")).toBeNull();
    expect(within(insights()).getByText("Chicken Cacciatore")).toBeTruthy();
    expect(within(insights()).getByText("Español")).toBeTruthy();
  });

  it("marks a fact learned from the last message as new", async () => {
    const replies: ChatResponse[] = [{
      reply: "Evitaré el camarón.", kind: "other", language: "es", quick_replies: [], steps: STEPS,
      cards: null, compared: null, recipe: null, meal_rules: [], learned: [2],
    }];
    memoryApi();
    const fetchMemory = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) =>
      url.endsWith("/chat/stream") ? streamed(replies.shift()) : fetchMemory(url, init)));
    window.location.hash = `#/s/${A}`;
    render(<App />);
    fireEvent.click(screen.getByLabelText("Show insights"));
    await screen.findByText("Mira estas.");
    expect(within(insights()).queryByText("new")).toBeNull();
    fireEvent.change(screen.getByLabelText("Message TastyAI"), { target: { value: "Soy alérgica al camarón" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await screen.findByText("Evitaré el camarón.");
    const shrimp = within(insights()).getByText("shrimp").closest(".fact") as HTMLElement;
    expect(within(shrimp).getByText("new")).toBeTruthy();
  });
});

describe("the Session trace screen (spec 014)", () => {
  const S = "11111111-2222-3333-4444-555555555555";
  const T1 = "0af7651916cd43dd8448eb211c80319c";
  const T2 = "1bf7651916cd43dd8448eb211c80319d";
  const at = "2026-12-03T12:00:00Z";
  const MESSAGES: Message[] = [
    { id: 1, role: "user", content: "chicken cacciatore", kind: "new", created_at: at, cards: [] },
    { id: 2, role: "assistant", content: "Here.", kind: null, created_at: at, cards: [], trace_id: T1 },
    { id: 3, role: "user", content: "the first one", kind: "confirm", created_at: at, cards: [] },
    { id: 4, role: "assistant", content: "Good pick.", kind: null, created_at: at, cards: [], trace_id: T2 },
    { id: 5, role: "user", content: "an old turn", kind: "other", created_at: at, cards: [] },
    { id: 6, role: "assistant", content: "Ok.", kind: null, created_at: at, cards: [], trace_id: null },
  ];
  const TRACE = {
    trace_id: T2, latency_ms: 4000, tokens: 2000, cost: 0.0042,
    steps: [
      { name: "read the message", kind: "model call", depth: 0, start_ms: 0, latency_ms: 800, tokens: 700, cost: 0.0001, model: "deepseek/deepseek-v4.1-flash" },
      { name: "make the picture", kind: "function", depth: 0, start_ms: 900, latency_ms: 3000, tokens: 0, cost: 0, model: null },
      { name: "get_recipes", kind: "MCP tool", depth: 1, start_ms: 950, latency_ms: 50, tokens: 0, cost: 0, model: null },
    ],
  };

  function traceApi(turn: (path: string) => Response) {
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      asked.push(path);
      if (path === `/sessions/${S}/trace`) {
        return new Response(JSON.stringify({ turns: [
          { trace_id: T1, latency_ms: 2000, tokens: 1000, cost: 0.0002 },
          { trace_id: T2, latency_ms: 4000, tokens: 2000, cost: 0.0042 },
        ] }), { status: 200 });
      }
      return turn(path);
    }));
    return asked;
  }

  it("pairs each message with the trace id of its reply", () => {
    expect(turnsOf(MESSAGES).map((t) => [t.number, t.message.content, t.traceId])).toEqual([
      [1, "chicken cacciatore", T1], [2, "the first one", T2], [3, "an old turn", null],
    ]);
  });

  it("shows the session totals, opens the latest turn, and reads another turn on click", async () => {
    const asked = traceApi((path) => new Response(JSON.stringify({ ...TRACE, trace_id: path.split("/").at(-1) }), { status: 200 }));
    render(<TraceScreen sessionId={S} messages={MESSAGES} />);
    const stats = () => document.querySelector(".stats") as HTMLElement;
    const stat = (label: string) => within(stats()).getByText(label).nextElementSibling?.textContent;
    await waitFor(() => expect(stat("Total tokens")).toBe("3,000"));
    expect([stat("Turns"), stat("Session cost"), stat("Average latency")]).toEqual(["3", "$0.0044", "3.0 s"]);
    expect(screen.getByText("4.0 s · 2,000 tok · $0.0042")).toBeTruthy();
    expect(screen.getByText("No trace")).toBeTruthy();

    await screen.findByText("Turn 2 · what ran, in order");
    const steps = await screen.findByRole("table", { name: "Steps" });
    expect(within(steps).getByText("read the message")).toBeTruthy();
    expect(within(steps).getByText("deepseek/deepseek-v4.1-flash")).toBeTruthy();
    // A step inside another step moves to the right.
    expect((within(steps).getByText("get_recipes").closest(".trace-name") as HTMLElement).style.paddingLeft).toBe("18px");
    expect(asked).toContain(`/sessions/${S}/trace/${T2}`);

    fireEvent.click(screen.getByText("1 · new").closest("button")!);
    await screen.findByText("Turn 1 · what ran, in order");
    await waitFor(() => expect(asked).toContain(`/sessions/${S}/trace/${T1}`));
  });

  it("says when Langfuse does not have the trace yet, and tries again", async () => {
    let ready = false;
    traceApi(() => ready
      ? new Response(JSON.stringify(TRACE), { status: 200 })
      : new Response(JSON.stringify({ detail: "Langfuse does not have this trace yet. Try again in a few seconds." }), { status: 404 }));
    render(<TraceScreen sessionId={S} messages={MESSAGES} />);
    expect(await screen.findByText(/does not have this trace yet/)).toBeTruthy();
    ready = true;
    fireEvent.click(screen.getByText("Try again"));
    expect(await screen.findByRole("table", { name: "Steps" })).toBeTruthy();
  });
});

describe("the checks on the Session trace screen (spec 016)", () => {
  const S = "11111111-2222-3333-4444-555555555555";
  const T = "0af7651916cd43dd8448eb211c80319c";
  const at = "2026-12-05T12:00:00Z";
  const MESSAGES: Message[] = [
    { id: 1, role: "user", content: "busco una cena con pollo", kind: "new", created_at: at, cards: [] },
    { id: 2, role: "assistant", content: "Aquí tienes.", kind: null, created_at: at, cards: [], trace_id: T },
  ];
  const SCORES: Score[] = [
    { name: "check: language", value: 1, comment: "lingua found es (0.98)" },
    { name: "check: recipe ids", value: 1, comment: "all 3 ids exist" },
    { name: "check: rules", value: 0, comment: "Lemon Chicken has lemon" },
    { name: "check: shape", value: 1, comment: "3 cards" },
    { name: "check: private rules", value: 1, comment: "no sentence of the private rules and no key" },
    { name: "judge: answered", value: 5, comment: "Muestra lo que pidió." },
    { name: "judge: short and useful", value: 2, comment: "Demasiado larga." },
    { name: "judge: reads well", value: 5, comment: "Natural." },
  ];
  const TRACE = { trace_id: T, latency_ms: 4000, tokens: 2000, cost: 0.004, steps: [] };

  function traceApi(scores: () => Score[]) {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      if (path === `/sessions/${S}/trace`) {
        return new Response(JSON.stringify({ turns: [{ trace_id: T, latency_ms: 4000, tokens: 2000, cost: 0.004, scores: scores() }] }), { status: 200 });
      }
      return new Response(JSON.stringify(TRACE), { status: 200 });
    }));
  }

  it("shows the five checks and the three judge scores in the chat language, with the reason on hover", async () => {
    traceApi(() => SCORES);
    render(<TraceScreen sessionId={S} messages={MESSAGES} language="es" />);
    const checks = await screen.findByLabelText("Comprobaciones");
    // The turn list has a short summary. A failed check or a low judge score makes it red.
    const line = screen.getByText("4/5 comprobaciones · juez 4.0");
    expect(line.className).toContain("bad");
    const rules = within(checks).getByText("Reglas cumplidas").closest("li")!;
    expect(rules.className).toBe("bad");
    expect(rules.getAttribute("title")).toBe("Lemon Chicken has lemon");
    expect(within(rules).getByText("falla")).toBeTruthy();
    expect(within(within(checks).getByText("Idioma").closest("li")!).getByText("correcto")).toBeTruthy();
    const short = within(checks).getByText("Corta y útil").closest("li")!;
    expect(short.className).toBe("bad");
    expect(short.getAttribute("title")).toBe("Demasiado larga.");
    expect(within(short).getByText("2/5")).toBeTruthy();
    expect(within(checks).getByText("Respondió lo pedido").closest("li")!.className).toBe("");
  });

  it("says Checking in the chat language until the scores arrive", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let arrived = false;
      traceApi(() => (arrived ? SCORES : []));
      render(<TraceScreen sessionId={S} messages={MESSAGES} language="pt" />);
      const checks = await screen.findByLabelText("Verificações");
      await waitFor(() => expect(within(checks).getByText("Verificando…")).toBeTruthy());
      arrived = true;
      await vi.advanceTimersByTimeAsync(CHECK_POLL_MS);
      await waitFor(() => expect(within(screen.getByLabelText("Verificações")).getByText("Regras mantidas")).toBeTruthy());
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows no judge score when the judge failed", async () => {
    traceApi(() => SCORES.slice(0, 5));
    render(<TraceScreen sessionId={S} messages={MESSAGES} />);
    expect(await screen.findByText("No judge score")).toBeTruthy();
    expect(screen.getByText("4/5 checks · judge –")).toBeTruthy();
  });

  it("does not wait for the checks: the chat has the reply as soon as its line arrives", async () => {
    const encoder = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(JSON.stringify({ type: "reply", reply: { reply: "Hola", kind: "other" } }) + "\n"));
        // The answer stays open while the API runs the checks.
      },
    });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status: 200 })));
    const reply = await api.chat(S, "hola");
    expect(reply.reply).toBe("Hola");
  });
});
