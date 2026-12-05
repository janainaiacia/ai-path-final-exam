import { pictureUrl, type Recipe } from "../api";
import { words } from "../words";
import { Check } from "./icons";

/**
 * Spec 011: the full recipe after a pick, in the person's language. Every number is estimated by AI.
 * The split of prep and cook shows only when it was kept (spec 009). Notes show only when there are notes.
 * The picture of the dish (spec 013) sits beside the title. A recipe without a picture shows the title alone.
 * A recipe in English in a chat in another language has a short note, in the chat language (spec 015).
 */
export function FullRecipe({ recipe, chatLanguage }: { recipe: Recipe; chatLanguage?: string | null }) {
  const w = words(recipe.language);
  // Spec 015: the translation failed, so the recipe is in English in a chat in another language.
  const inEnglish = Boolean(chatLanguage) && chatLanguage !== "en" && recipe.language === "en";
  const e = recipe.estimate;
  return (
    <article className="recipe">
      <div className="recipe-band">
        <span className="eyebrow recipe-eyebrow"><Check size={14} />{w.yourRecipe}</span>
        {e && <span className="mono small">{e.total_minutes} min · {e.servings} {w.servings.toLowerCase()}</span>}
      </div>
      <div className="recipe-body">
        <div className="recipe-top">
          {recipe.image && (
            <img className="recipe-picture" src={pictureUrl(recipe.image)} width={512} height={512}
              alt={w.picture.replace("{title}", recipe.title)} />
          )}
          <div className="recipe-head">
            <h2 className="recipe-title">{recipe.title}</h2>
            {inEnglish && <p className="small muted no-margin" role="note">{words(chatLanguage).englishNote}</p>}
            {e ? (
              <>
                <div className="chips">
                  <TimeChip name={w.total} value={`${e.total_minutes} min`} />
                  {e.prep_minutes !== null && <TimeChip name={w.prep} value={`${e.prep_minutes} min`} />}
                  {e.cook_minutes !== null && <TimeChip name={w.cook} value={`${e.cook_minutes} min`} />}
                  <TimeChip name={w.servings} value={String(e.servings)} />
                </div>
                <span className="small muted">{w.estimated}. {w.totalNote}</span>
              </>
            ) : (
              <span className="small muted">{w.notAvailable}</span>
            )}
          </div>
        </div>

        {e && (
          <div className="stack-8">
            <div className="small muted">{w.perServing[0].toUpperCase() + w.perServing.slice(1)} · {w.estimated}</div>
            <div className="nutrition">
              <Nutrient className="tone-orange" name={w.calories} value={`${e.calories} kcal`} />
              <Nutrient className="tone-green" name={w.carbs} value={`${e.carbs_g} g`} />
              <Nutrient className="tone-indigo" name={w.protein} value={`${e.protein_g} g`} />
              <Nutrient className="tone-purple" name={w.fat} value={`${e.fat_g} g`} />
            </div>
          </div>
        )}

        <div className="recipe-columns">
          <section className="recipe-ingredients">
            <h3 className="eyebrow muted">{w.ingredients}</h3>
            <ul className="dots">
              {recipe.ingredients.map((line, i) => <li key={i}>{line}</li>)}
            </ul>
          </section>
          <section className="recipe-steps">
            <h3 className="eyebrow muted">{w.steps}</h3>
            <ol className="numbered">
              {recipe.steps.map((line, i) => (
                <li key={i}><span className="step-number mono" aria-hidden="true">{i + 1}</span><span>{line}</span></li>
              ))}
            </ol>
            {recipe.notes.length > 0 && (
              <>
                <h3 className="eyebrow muted">{w.notes}</h3>
                <ul className="notes">
                  {recipe.notes.map((line, i) => <li key={i}>{line}</li>)}
                </ul>
              </>
            )}
          </section>
        </div>
      </div>
    </article>
  );
}

function TimeChip({ name, value }: { name: string; value: string }) {
  return <span className="time-chip"><span className="muted">{name}</span><span className="mono">{value}</span></span>;
}

function Nutrient({ className, name, value }: { className: string; name: string; value: string }) {
  return (
    <div className={`nutrient ${className}`}>
      <div className="small nutrient-name">{name}</div>
      <div className="mono nutrient-value">{value}</div>
    </div>
  );
}
