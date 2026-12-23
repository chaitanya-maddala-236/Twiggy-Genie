"""Run the 40 sample intents through the configured server-side Groq agent."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop("DATABASE_URL_POOLED", None)
os.environ["DATABASE_URL"] = os.getenv("GROQ_EVAL_DATABASE_URL", f"sqlite:///{ROOT / '.groq-eval.db'}")

from fastapi.testclient import TestClient

from app.evaluation import INTENTS_PATH, _chat_result, check_expectation, fixed_market_clock
from app.main import app


PRICING_PATH = ROOT / "data" / "groq_pricing.json"


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 2)


def estimate_cost(usage: dict[str, Any], pricing: dict[str, Any]) -> float | None:
    if int(usage.get("request_count", 0) or 0) == 0:
        return 0.0
    if not usage.get("usage_reported"):
        return None
    reported_model = usage.get("model") or usage.get("configured_model")
    if reported_model != pricing.get("model"):
        raise RuntimeError(f"No verified pricing snapshot for Groq model {reported_model!r}. Refresh data/groq_pricing.json before evaluating.")
    rates = pricing["usd_per_million_tokens"]
    total = max(int(usage.get("input_tokens", 0)) - int(usage.get("cached_input_tokens", 0)), 0) * rates["input"]
    total += int(usage.get("cached_input_tokens", 0)) * rates["cached_input"]
    total += int(usage.get("output_tokens", 0)) * rates["output"]
    return total / 1_000_000


def run(limit: int = 40) -> dict[str, Any]:
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("Live Groq evaluation requires GROQ_API_KEY in the server environment. No request was sent.")
    pricing = json.loads(PRICING_PATH.read_text(encoding="utf-8"))
    os.environ["LLM_PROVIDER"] = "groq"
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[:limit]
    rows: list[dict[str, Any]] = []
    latencies: list[float] = []
    tool_counts: list[int] = []
    token_total = 0
    cost_total = 0.0
    all_usage_available = True

    with fixed_market_clock(), TestClient(app) as client:
        for intent in intents:
            profile = intent["profile"]
            token_response = client.post("/api/eval/token", json={
                "diet": profile.get("diet", "veg"),
                "allergens": profile.get("allergens", []),
                "city": profile.get("city", "Bengaluru"),
                "budget": profile.get("budget", 500),
            })
            token_response.raise_for_status()
            headers = {"Authorization": f"Bearer {token_response.json()['token']}"}
            started = time.perf_counter()
            response = client.post("/api/chat", headers=headers, json={"message": intent["text"], "language": "en"})
            elapsed_ms = (time.perf_counter() - started) * 1000
            response.raise_for_status()
            result = _chat_result(response)
            passed, failures, tool_count = check_expectation(intent, result, profile)
            usage = result.get("llm_usage") or {}
            if usage.get("request_count", 0) and (usage.get("model") or usage.get("configured_model")) != pricing.get("model"):
                raise RuntimeError(f"No verified pricing snapshot for Groq model {usage.get('model')!r}. Refresh data/groq_pricing.json before evaluating.")
            cost = estimate_cost(usage, pricing)
            if cost is None:
                all_usage_available = False
            else:
                cost_total += cost
            token_total += int(usage.get("total_tokens", 0) or 0)
            latencies.append(elapsed_ms)
            tool_counts.append(tool_count)
            rows.append({
                "id": intent["id"],
                "prompt": intent["text"],
                "success": passed,
                "failures": failures,
                "constraint_violations": sum("violation" in failure.lower() or "allergen item" in failure.lower() for failure in failures),
                "clarification_expected": intent.get("expect", {}).get("asks_clarifying_question"),
                "clarification_observed": bool(result.get("clarification_required")),
                "latency_ms": round(elapsed_ms, 2),
                "mcp_tool_calls": tool_count,
                "model": usage.get("model"),
                "usage": usage,
                "estimated_cost_usd": round(cost, 8) if cost is not None else None,
                "assistant": result.get("text", ""),
            })

    successes = sum(bool(row["success"]) for row in rows)
    clarification_rows = [row for row in rows if row["clarification_expected"] is not None]
    clarification_correct = sum(row["clarification_expected"] == row["clarification_observed"] for row in clarification_rows)
    return {
        "mode": "live_groq",
        "provider": "Groq",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model": rows[0].get("model") if rows else None,
        "pricing_snapshot": pricing,
        "intents_run": len(rows),
        "task_success_count": successes,
        "task_success_rate": round(successes / len(rows), 4) if rows else 0,
        "constraint_violations": sum(int(row["constraint_violations"]) for row in rows),
        "clarification_accuracy": round(clarification_correct / len(clarification_rows), 4) if clarification_rows else None,
        "clarification_cases": len(clarification_rows),
        "average_mcp_tool_calls": round(statistics.mean(tool_counts), 2) if tool_counts else 0,
        "latency_ms": {
            "average": round(statistics.mean(latencies), 2) if latencies else None,
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
        },
        "usage_complete": all_usage_available,
        "total_reported_tokens": token_total,
        "estimated_total_cost_usd": round(cost_total, 8) if all_usage_available else None,
        "estimated_cost_per_intent_usd": round(cost_total / len(rows), 8) if all_usage_available and rows else None,
        "cost_method": "Per-request Groq API usage multiplied by the dated input/cached-input/output pricing snapshot. Estimates exclude taxes and provider-side billing adjustments.",
        "results": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--out", default="reports/evaluation-groq.json")
    args = parser.parse_args()
    try:
        report = run(max(1, min(40, args.limit)))
    except Exception as error:
        print(f"Groq evaluation did not complete: {error}", file=sys.stderr)
        return 1
    destination = ROOT / args.out
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Live Groq intents: {report['intents_run']}")
    print(f"Task success: {report['task_success_count']} / {report['intents_run']} ({report['task_success_rate']:.1%})")
    print(f"Token usage complete: {report['usage_complete']}")
    print(f"Estimated cost: {report['estimated_total_cost_usd']}")
    print(f"Report: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
