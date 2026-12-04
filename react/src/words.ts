// Spec 010: the words the screen adds around the recipe come from this fixed list, in the
// language of the chat. The frame of the app (session list, Insights) stays in English.

export const LANGUAGE_NAMES: Record<string, string> = { en: "English", es: "Español", pt: "Português" };

const EN = {
  option: "Option",
  estimated: "Estimated by AI",
  perServing: "per serving",
  notAvailable: "Time and nutrition are not available.",
  yourRecipe: "Your recipe",
  total: "Total",
  prep: "Prep",
  cook: "Cook",
  servings: "Servings",
  calories: "Calories",
  carbs: "Carbs",
  protein: "Protein",
  fat: "Fat",
  ingredients: "Ingredients",
  steps: "Steps",
  notes: "Notes",
  // The alt text of the picture of the dish (spec 013). {title} is the recipe title.
  picture: "AI-made picture of {title}",
  comparison: "Comparison",
  recipe: "Recipe",
  time: "Time",
  carbsUnit: "g carbs",
  totalNote: "Total is the time until the dish is ready to eat.",
  choose: "Choose this recipe",
  // The message a click on a card adds to the chat. {title} is the card title.
  pick: "I'll take {title}",
  // Spec 015: when every try of the translation failed, the recipe shows in English with this note.
  englishNote: "The translation is not available right now, so the recipe is in English.",
  // Spec 015: the steps the screen shows while a message runs, by node of the graph. The recipe agent's
  // nodes share one name. A node that is not here, such as "load memory", is not shown.
  stepNames: {
    "read the message": "Reading your message",
    search: "Searching recipes",
    "recipe agent": "Looking for better recipes",
    think: "Looking for better recipes",
    "use the tools": "Looking for better recipes",
    estimate: "Estimating times and nutrition",
    compare: "Comparing the recipes",
    "open the recipe": "Opening the recipe",
    "make the picture": "Making the picture",
    "translate the recipe": "Translating the recipe",
    reply: "Writing the reply",
  } as Record<string, string>,
};

export type Words = typeof EN;

const WORDS: Record<string, Words> = {
  en: EN,
  es: {
    option: "Opción",
    estimated: "Estimado por IA",
    perServing: "por porción",
    notAvailable: "El tiempo y la nutrición no están disponibles.",
    yourRecipe: "Tu receta",
    total: "Total",
    prep: "Preparación",
    cook: "Cocción",
    servings: "Porciones",
    calories: "Calorías",
    carbs: "Carbohidratos",
    protein: "Proteína",
    fat: "Grasa",
    ingredients: "Ingredientes",
    steps: "Pasos",
    notes: "Notas",
    picture: "Imagen de {title} generada por IA",
    comparison: "Comparación",
    recipe: "Receta",
    time: "Tiempo",
    carbsUnit: "g carbohidratos",
    totalNote: "Total es el tiempo hasta que el plato está listo para comer.",
    choose: "Elegir esta receta",
    pick: "Me quedo con {title}",
    englishNote: "La traducción no está disponible ahora, así que la receta está en inglés.",
    stepNames: {
      "read the message": "Leyendo tu mensaje",
      search: "Buscando recetas",
      "recipe agent": "Buscando mejores recetas",
      think: "Buscando mejores recetas",
      "use the tools": "Buscando mejores recetas",
      estimate: "Estimando tiempos y nutrición",
      compare: "Comparando las recetas",
      "open the recipe": "Abriendo la receta",
      "make the picture": "Haciendo la imagen",
      "translate the recipe": "Traduciendo la receta",
      reply: "Escribiendo la respuesta",
    },
  },
  pt: {
    option: "Opção",
    estimated: "Estimado por IA",
    perServing: "por porção",
    notAvailable: "Tempo e nutrição não estão disponíveis.",
    yourRecipe: "Sua receita",
    total: "Total",
    prep: "Preparo",
    cook: "Cozimento",
    servings: "Porções",
    calories: "Calorias",
    carbs: "Carboidratos",
    protein: "Proteína",
    fat: "Gordura",
    ingredients: "Ingredientes",
    steps: "Passos",
    notes: "Notas",
    picture: "Imagem de {title} gerada por IA",
    comparison: "Comparação",
    recipe: "Receita",
    time: "Tempo",
    carbsUnit: "g carboidratos",
    totalNote: "Total é o tempo até o prato ficar pronto para comer.",
    choose: "Escolher esta receita",
    pick: "Vou escolher {title}",
    englishNote: "A tradução não está disponível agora, então a receita está em inglês.",
    stepNames: {
      "read the message": "Lendo sua mensagem",
      search: "Buscando receitas",
      "recipe agent": "Buscando receitas melhores",
      think: "Buscando receitas melhores",
      "use the tools": "Buscando receitas melhores",
      estimate: "Estimando tempos e nutrição",
      compare: "Comparando as receitas",
      "open the recipe": "Abrindo a receita",
      "make the picture": "Fazendo a imagem",
      "translate the recipe": "Traduzindo a receita",
      reply: "Escrevendo a resposta",
    },
  },
};

/** The names of the steps that finished, in order, each name once (spec 015). */
export function stepNames(nodes: string[], language: string | null | undefined): string[] {
  const names = words(language).stepNames;
  return [...new Set(nodes.map((node) => names[node]).filter((name): name is string => Boolean(name)))];
}

/** The words for a language. Any other language gets English. */
export function words(language: string | null | undefined): Words {
  return WORDS[language ?? "en"] ?? EN;
}
