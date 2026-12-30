"""CLI Этапа 4: сборка витрины web/public/data. По умолчанию — без Ollama."""

import argparse
import resource
import time
from pathlib import Path

from export_web import build_web


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Этап 4: витрина для веба")
    parser.add_argument("--use-llm", action="store_true", help="Перефразировать топ-30 пояснений через локальную Ollama")
    parser.add_argument("--llm-model", default="llama3.1:8b")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "web" / "public" / "data"
    started = time.perf_counter()
    summary = build_web(root / "data" / "raw", root / "data" / "processed", root / "data" / "ml", out_dir)
    if args.use_llm:
        from explanations import enrich_with_llm

        enriched = 0
        for consumer in summary["consumers"]:
            if consumer["explanation"] is not None and enriched < 30:
                consumer["explanation"] = enrich_with_llm(consumer["explanation"], model=args.llm_model)
                enriched += 1
        import json

        with open(out_dir / "summary.json", "w", encoding="utf-8") as handle:
            json.dump(summary, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    total_mb = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file()) / 1024 / 1024
    print(
        f"elapsed: {time.perf_counter() - started:.1f}s, "
        f"peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB, "
        f"web/public/data: {total_mb:.1f} MB"
    )
    print(f"summary.json: {(out_dir / 'summary.json').stat().st_size / 1024 / 1024:.2f} MB")
