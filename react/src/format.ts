import type { Step } from "./api";

export function latency(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function tokens(count: number): string {
  return count.toLocaleString("en-US");
}

/** The real cost from OpenRouter. Small costs keep two significant digits, such as $0.00041. */
export function cost(dollars: number): string {
  if (dollars === 0) return "$0";
  return dollars < 0.01 ? `$${Number(dollars.toPrecision(2))}` : `$${dollars.toFixed(3)}`;
}

/** The totals of one reply. The steps of a turn run one after another, so the times add up. */
export function totals(steps: Step[]) {
  return {
    latencyMs: steps.reduce((sum, s) => sum + s.latency_ms, 0),
    tokens: steps.reduce((sum, s) => sum + s.tokens, 0),
    cost: steps.reduce((sum, s) => sum + s.cost, 0),
  };
}
