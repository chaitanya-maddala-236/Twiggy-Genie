"""Run a destructive-isolated ordering concurrency benchmark on a Neon staging branch.

The benchmark creates test users, simulated orders, and rate-limit rows. It must
never be pointed at a production database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 2)


def _measure(function: Callable[[], Any]) -> tuple[Any, float, str | None]:
    started = time.perf_counter()
    try:
        return function(), (time.perf_counter() - started) * 1000, None
    except Exception as error:
        return None, (time.perf_counter() - started) * 1000, getattr(error, "code", type(error).__name__)


def run(workers: int) -> dict[str, Any]:
    raw_url = os.getenv("STAGING_DATABASE_URL", "").strip()
    branch_label = os.getenv("NEON_STAGING_BRANCH", "").strip()
    if not raw_url:
        raise RuntimeError("Set STAGING_DATABASE_URL to a dedicated Neon staging branch URL.")
    parsed = make_url(raw_url)
    if parsed.get_backend_name() != "postgresql" or not (parsed.host or "").lower().endswith("neon.tech"):
        raise RuntimeError("The target must be a PostgreSQL URL hosted on Neon.")
    if "staging" not in branch_label.lower():
        raise RuntimeError("Set NEON_STAGING_BRANCH to a label containing 'staging' after verifying the branch in Neon.")
    os.environ.pop("DATABASE_URL_POOLED", None)
    os.environ["DATABASE_URL"] = raw_url
    os.environ["LLM_PROVIDER"] = "local"

    from app import commerce
    from app.db import Cart, Order, OrderConfirmation, RateLimitBucket, SessionLocal, engine, utcnow
    from app.security import create_user, token_digest
    from app.seed import initialize_catalog
    from sqlalchemy import func, select, text

    original_open_check = commerce.restaurant_is_open
    deterministic_lunch = datetime(2026, 6, 15, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    commerce.restaurant_is_open = lambda restaurant, now=None: original_open_check(restaurant, now or deterministic_lunch)
    try:
        initialize_catalog()
        run_id = str(uuid4())

        def new_user(label: str) -> str:
            with SessionLocal() as db:
                user, _, _ = create_user(
                    db,
                    email=f"benchmark-{label}-{run_id[:8]}-{uuid4().hex[:6]}@twiggy.local",
                    city="Bengaluru",
                    diet="veg",
                    allergens=[],
                    budget=100000,
                )
                return user.id

        user_id = new_user("cart")
        other_user_id = new_user("replay")
        with SessionLocal() as db:
            restaurants = commerce.search_restaurants(db, user_id, city="Bengaluru", open_now=True, limit=50)["restaurants"]
            selected = None
            for restaurant in restaurants:
                menu = commerce.get_menu(db, user_id, restaurant["id"], limit=100)["dishes"]
                selected = next((dish for dish in menu if dish.get("eligible_for_profile") and dish.get("price_rupees", 999999) <= 2000), None)
                if selected:
                    break
            if not selected:
                raise RuntimeError("No eligible seeded dish was found on the staging branch.")
            dish_id = selected["id"]

        with SessionLocal() as db:
            commerce.get_active_cart(db, user_id)
            commerce.add_to_cart(db, user_id, dish_id, 1)

        measurements: list[float] = []
        failures: list[str] = []
        cart_errors: list[str] = []
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = []
            for _ in range(workers):
                def edit_cart():
                    with SessionLocal() as db:
                        return commerce.add_to_cart(db, user_id, dish_id, 1)
                futures.append(pool.submit(_measure, edit_cart))
            for future in as_completed(futures):
                _, elapsed, error = future.result()
                measurements.append(elapsed)
                if error:
                    cart_errors.append(error)
        cart_wall_seconds = max(time.perf_counter() - started, 0.000001)

        with SessionLocal() as db:
            commerce.get_active_cart(db, user_id)
        preview_results: list[dict[str, Any]] = []
        preview_errors: list[str] = []
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = []
            for _ in range(workers):
                def preview():
                    with SessionLocal() as db:
                        return commerce.preview_order(db, user_id, high_value_approved=True)
                futures.append(pool.submit(_measure, preview))
            for future in as_completed(futures):
                value, elapsed, error = future.result()
                measurements.append(elapsed)
                if error:
                    preview_errors.append(error)
                elif value:
                    preview_results.append(value)
        preview_wall_seconds = max(time.perf_counter() - started, 0.000001)
        if not preview_results:
            raise RuntimeError(f"All concurrent previews failed: {preview_errors}")
        confirmation_id = preview_results[0]["confirmation_id"]

        placement_results: list[dict[str, Any]] = []
        placement_errors: list[str] = []
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = []
            for _ in range(workers):
                def place():
                    with SessionLocal() as db:
                        return commerce.place_order(db, user_id, confirmation_id)
                futures.append(pool.submit(_measure, place))
            for future in as_completed(futures):
                value, elapsed, error = future.result()
                measurements.append(elapsed)
                if error:
                    placement_errors.append(error)
                elif value:
                    placement_results.append(value)
        placement_wall_seconds = max(time.perf_counter() - started, 0.000001)
        returned_order_ids = sorted({row["order_id"] for row in placement_results})
        with SessionLocal() as db:
            orders_for_user = int(db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id)) or 0)

        _, replay_ms, replay_error = _measure(lambda: _place_for_user(other_user_id, confirmation_id, SessionLocal, commerce))
        measurements.append(replay_ms)
        replay_rejected = replay_error is not None

        with SessionLocal() as db:
            commerce.get_active_cart(db, user_id)
            commerce.add_to_cart(db, user_id, dish_id, 1)
            expired = commerce.preview_order(db, user_id)
            confirmation = db.get(OrderConfirmation, token_digest(expired["confirmation_id"]))
            confirmation.expires_at = utcnow()
            db.commit()
        _, expiry_ms, expiry_error = _measure(lambda: _place_for_user(user_id, expired["confirmation_id"], SessionLocal, commerce))
        measurements.append(expiry_ms)

        rollback_key = hashlib.sha256(f"benchmark-rollback-{run_id}".encode()).hexdigest()
        with SessionLocal() as db:
            db.add(RateLimitBucket(bucket_key=rollback_key, window_started_at=1, hits=1))
            db.flush()
            db.rollback()
        with SessionLocal() as db:
            rollback_clean = db.get(RateLimitBucket, rollback_key) is None

        pool_measurements: list[float] = []
        pool_errors: list[str] = []
        def pool_probe() -> None:
            with SessionLocal() as db:
                db.execute(text("SELECT 1")).scalar_one()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_measure, pool_probe) for _ in range(workers * 2)]
            for future in as_completed(futures):
                _, elapsed, error = future.result()
                pool_measurements.append(elapsed)
                if error:
                    pool_errors.append(error)
        measurements.extend(pool_measurements)

        total_wall = cart_wall_seconds + preview_wall_seconds + placement_wall_seconds
        all_errors = cart_errors + preview_errors + placement_errors + pool_errors
        expected_conflict_codes = {"CART_STALE", "BUDGET_EXCEEDED", "VALIDATION_ERROR"}
        expected_conflicts = sum(error in expected_conflict_codes or error == "StaleDataError" for error in cart_errors)
        unexpected_database_errors = sum(error not in expected_conflict_codes for error in all_errors)
        report = {
            "mode": "neon_staging_concurrency",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "target_branch_label": branch_label,
            "database_host_class": "Neon PostgreSQL",
            "workers": workers,
            "operations": {
                "cart_edits": {"attempted": workers, "errors": len(cart_errors), "error_codes": cart_errors},
                "concurrent_previews": {"attempted": workers, "succeeded": len(preview_results), "errors": preview_errors},
                "same_confirmation_placement_retries": {"attempted": workers, "succeeded": len(placement_results), "unique_returned_order_ids": returned_order_ids, "orders_in_db": orders_for_user, "duplicate_orders": max(0, orders_for_user - 1), "errors": placement_errors},
                "cross_user_confirmation_replay_rejected": replay_rejected,
                "expired_confirmation_rejected": expiry_error == "CONFIRMATION_EXPIRED",
                "transaction_rollback_clean": rollback_clean,
                "connection_pool_probe": {"attempted": workers * 2, "errors": pool_errors},
            },
            "throughput_requests_per_second": round((workers * 3) / total_wall, 2),
            "latency_ms": {
                "average": round(statistics.mean(measurements), 2) if measurements else None,
                "p50": percentile(measurements, 0.50),
                "p95": percentile(measurements, 0.95),
                "p99": percentile(measurements, 0.99),
            },
            "deadlock_count": sum("deadlock" in error.lower() for error in cart_errors + preview_errors + placement_errors + pool_errors),
            "expected_cart_conflicts": expected_conflicts,
            "database_error_count": unexpected_database_errors,
            "transaction_failure_count": len(placement_errors) + len(pool_errors),
            "notes": [
                "The benchmark uses a deterministic lunch-time availability check so seeded opening hours do not make the run depend on wall-clock time.",
                "Orders created by this benchmark are TwiggyLocalProvider simulated orders on the explicitly labeled Neon staging branch.",
                "Run a separate controlled production smoke only after reviewing this staging report.",
            ],
        }
        return report
    finally:
        commerce.restaurant_is_open = original_open_check
        engine.dispose()


def _place_for_user(user_id: str, confirmation_id: str, session_factory, commerce_module):
    with session_factory() as db:
        return commerce_module.place_order(db, user_id, confirmation_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-staging", action="store_true", help="Confirm that STAGING_DATABASE_URL is a disposable Neon staging branch.")
    parser.add_argument("--workers", type=int, default=20)
    parser.add_argument("--out", default="reports/neon-concurrency-staging.json")
    args = parser.parse_args()
    if not args.confirm_staging:
        print("Refusing to run without --confirm-staging. This creates test users and simulated orders.", file=sys.stderr)
        return 2
    if not 2 <= args.workers <= 40:
        print("--workers must be between 2 and 40.", file=sys.stderr)
        return 2
    try:
        report = run(args.workers)
    except Exception as error:
        print(f"Neon staging benchmark did not complete: {error}", file=sys.stderr)
        return 1
    destination = Path(args.out)
    if not destination.is_absolute():
        destination = Path(__file__).resolve().parents[1] / destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Neon staging benchmark report: {destination}")
    print(f"P50/P95/P99 ms: {report['latency_ms']['p50']} / {report['latency_ms']['p95']} / {report['latency_ms']['p99']}")
    print(f"Duplicate orders: {report['operations']['same_confirmation_placement_retries']['duplicate_orders']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
