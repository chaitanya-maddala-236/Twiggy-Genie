from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PRICING_PATH = ROOT / "data" / "groq_pricing.json"


def estimate_cost(usage: dict[str, Any]) -> dict[str, Any]:
    """Add a dated model-price estimate only when provider usage is complete."""
    result = {"estimated_cost_usd": None, "pricing_snapshot_date": None, "pricing_source": None}
    if not usage.get("usage_reported") or int(usage.get("request_count", 0) or 0) == 0:
        return {**result, "estimated_cost_usd": 0.0 if int(usage.get("request_count", 0) or 0) == 0 else None}
    try:
        pricing = json.loads(PRICING_PATH.read_text(encoding="utf-8"))
        model = usage.get("model") or usage.get("configured_model")
        if model != pricing.get("model"):
            return result
        rates = pricing["usd_per_million_tokens"]
        prompt_tokens = max(0, int(usage.get("input_tokens", 0)))
        cached_tokens = min(prompt_tokens, max(0, int(usage.get("cached_input_tokens", 0))))
        output_tokens = max(0, int(usage.get("output_tokens", 0)))
        cost = (
            (prompt_tokens - cached_tokens) * rates["input"]
            + cached_tokens * rates["cached_input"]
            + output_tokens * rates["output"]
        ) / 1_000_000
        return {
            "estimated_cost_usd": round(cost, 10),
            "pricing_snapshot_date": pricing.get("retrieved_at"),
            "pricing_source": pricing.get("source"),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return result
