"""CLI Этапа 2: инъекция аномалий в data/raw -> data/processed."""

import resource
import time
from pathlib import Path

from anomalies import build_processed


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    started = time.perf_counter()
    result = build_processed(root / "data" / "raw", root / "data" / "processed")
    print(
        f"elapsed: {time.perf_counter() - started:.1f}s, "
        f"peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB, "
        f"cases: {result['n_cases']}, events: {result['n_events']}, acts: {result['n_acts']}"
    )
