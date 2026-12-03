import type { Compared } from "../api";
import { words } from "../words";

/** Spec 009: on a compare turn, the recipes side by side: minutes, carbs, and calories. The bar shows the time. */
export function Comparison({ rows, language }: { rows: Compared[]; language: string | null }) {
  const w = words(language);
  const longest = Math.max(1, ...rows.map((r) => r.minutes ?? 0));
  const fastest = Math.min(...rows.filter((r) => r.minutes !== null).map((r) => r.minutes as number));
  return (
    <div className="panel comparison">
      <div className="panel-head">
        <span className="eyebrow muted">{w.comparison}</span>
        <span className="small muted">{w.estimated} · {w.perServing}</span>
      </div>
      <div className="scroll-x">
        <table className="compare-table">
          <thead>
            <tr>
              <th scope="col">{w.recipe}</th>
              <th scope="col">{w.time}</th>
              <th scope="col" className="num">min</th>
              <th scope="col" className="num">{w.carbs}</th>
              <th scope="col" className="num">kcal</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const best = row.minutes !== null && row.minutes === fastest;
              return (
                <tr key={row.id} className={best ? "best" : undefined}>
                  <th scope="row">{row.title}</th>
                  {row.minutes === null ? (
                    <td colSpan={4} className="small muted">{w.notAvailable}</td>
                  ) : (
                    <>
                      <td>
                        <div className="bar"><div className="bar-fill" style={{ width: `${Math.max(4, (row.minutes / longest) * 100)}%` }} /></div>
                      </td>
                      <td className="num mono">{row.minutes}</td>
                      <td className="num mono">{row.carbs_g} g</td>
                      <td className="num mono">{row.calories}</td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
