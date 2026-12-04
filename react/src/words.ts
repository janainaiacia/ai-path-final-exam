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
  },
};

/** The words for a language. Any other language gets English. */
export function words(language: string | null | undefined): Words {
  return WORDS[language ?? "en"] ?? EN;
}
