from __future__ import annotations

import os
import time

from .commerce import advance_order_lifecycle
from .db import Restaurant, SessionLocal, create_schema
from .seed import seed_catalog


def run() -> None:
    create_schema()
    with SessionLocal() as db:
        if db.query(Restaurant).count() < 120:
            seed_catalog()
    step = int(os.getenv("ORDER_STEP_SECONDS", "8"))
    print(f"Twiggy order simulator running with {step}s lifecycle steps")
    while True:
        with SessionLocal() as db:
            count = advance_order_lifecycle(db, step_seconds=step)
        if count:
            print(f"advanced {count} order status event(s)")
        time.sleep(2)


if __name__ == "__main__":
    run()
