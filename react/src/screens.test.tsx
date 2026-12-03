// Spec 011: the screens, with a fake API. No real model is called.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App, { parseRoute } from "./App";
import type { ChatResponse, Recipe } from "./api";
import { RecipeCard } from "./components/RecipeCards";
import { FullRecipe } from "./components/FullRecipe";
import { Comparison } from "./components/Comparison";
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

  it("shows only the total when the split was dropped, and the notes when there are notes", () => {
    render(<FullRecipe recipe={{ ...RECIPE, language: "en", notes: ["Can also use thighs."],
      estimate: { ...RECIPE.estimate!, prep_minutes: null, cook_minutes: null } }} />);
    expect(screen.queryByText("Prep")).toBeNull();
    expect(screen.getByText("Notes")).toBeTruthy();
    expect(screen.getByText("Can also use thighs.")).toBeTruthy();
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
    if (path === "/chat") return json(replies.shift());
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
    expect(screen.getByText("What would you like to eat today?")).toBeTruthy();
    expect(screen.getByText("No reply yet. Time, tokens, cost and models show up after a reply.")).toBeTruthy();

    fireEvent.click(screen.getByText("Una cena vegana en 20 minutos"));
    await screen.findByText("Aquí tienes tres cenas.");

    // The first message created the session, then went to POST /chat with that id.
    expect(sent.find((s) => s.path === "/chat")?.body).toEqual({ session_id: SESSION, message: "Una cena vegana en 20 minutos" });
    expect(screen.getAllByText("Pizza baja en carbohidratos").length).toBeGreaterThan(0);
    expect(screen.getByText("Español, detected automatically")).toBeTruthy();
    expect(screen.getByText("¿Algo más rápido?")).toBeTruthy();

    const insights = screen.getByRole("complementary", { name: "Insights" });
    expect(within(insights).getByText("5.9 s")).toBeTruthy();
    expect(within(insights).getByText("2,400")).toBeTruthy();
    expect(within(insights).getByText("$0.0003")).toBeTruthy();
    expect(within(insights).getByText("Recipes returned · 2")).toBeTruthy();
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
    expect(sent.filter((s) => s.path === "/chat").map((s) => (s.body as { message: string }).message))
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
    expect(sent.filter((s) => s.path === "/chat").at(-1)?.body)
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
      if (path === "/chat") {
        const body = JSON.parse(init!.body as string);
        chats.push(body);
        if (body.session_id === OLD) return json({ detail: "Session not found. Start one with POST /sessions." }, 404);
        return json({ reply: "Claro, aqui estão outras.", kind: "new", language: "pt", quick_replies: [], steps: STEPS,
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
