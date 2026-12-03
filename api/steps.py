"""The steps of one turn, for the trace that POST /chat returns (spec 006)."""

import time


def step(name: str, kind: str, started: float, tokens: int = 0, model: str | None = None, cost: float = 0.0) -> dict:
    """kind is agent, model call, MCP tool, API tool, or function. model and cost only when a model ran."""
    return {"name": name, "kind": kind, "latency_ms": round((time.perf_counter() - started) * 1000), "tokens": tokens,
            "model": model, "cost": cost}
