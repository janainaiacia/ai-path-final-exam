import type { Card } from "../api";
import { words } from "../words";
import { Layers, Pan, Pot } from "./icons";

// Each card gets one of three bands from the design, in turn.
const BANDS = [
  { band: "band-orange", Icon: Pot, stroke: "var(--orange-stroke)" },
  { band: "band-green", Icon: Layers, stroke: "var(--green)" },
  { band: "band-indigo", Icon: Pan, stroke: "var(--indigo)" },
];

/** Spec 011: a short card. The title in the person's language and the short estimate. No ingredients, no steps. */
export function RecipeCard({ card, language }: { card: Card; language: string | null }) {
  const w = words(language);
  const { band, Icon, stroke } = BANDS[(card.position - 1) % BANDS.length];
  const hasEstimate = card.minutes !== null;
  return (
    <article className="card">
      <div className={`card-band ${band}`}>
        <span className="eyebrow">{w.option} {card.position}</span>
        <Icon color={stroke} />
      </div>
      <div className="card-body">
        <h2 className="card-title">{card.title}</h2>
        {hasEstimate ? (
          <>
            <div className="chips mono">
              <span className="chip">{card.minutes} min</span>
              {card.carbs_g !== null && <span className="chip">{card.carbs_g} {w.carbsUnit}</span>}
              {card.calories !== null && <span className="chip">{card.calories} kcal</span>}
            </div>
            <span className="small muted">{w.estimated} · {w.perServing}</span>
          </>
        ) : (
          <span className="small muted">{w.notAvailable}</span>
        )}
      </div>
    </article>
  );
}

export function RecipeCards({ cards, language }: { cards: Card[]; language: string | null }) {
  return (
    <div className="card-grid">
      {cards.map((card) => <RecipeCard key={card.id} card={card} language={language} />)}
    </div>
  );
}
