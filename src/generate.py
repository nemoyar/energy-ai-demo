"""Точка входа Этапа 1: генерация топологии и чистых профилей."""

import resource
import time
from pathlib import Path

import pandas as pd

from profiles import generate_all_profiles
from topology import generate_consumers, generate_substations, generate_weather


def build_all(data_dir: Path) -> dict:
    """Полная генерация датасета Этапа 1 в data_dir/raw/."""
    started = time.perf_counter()
    try:
        from geocode import load_or_fetch_streets

        street_centers = load_or_fetch_streets(data_dir / "osm_streets.json")
    except Exception as error:  # Overpass недоступен — fallback на якоря
        print(f"OSM streets unavailable ({error}), using fallback coordinates")
        street_centers = None
    substations = generate_substations(street_centers)
    consumers = generate_consumers(substations)
    weather = generate_weather()
    data_dir.mkdir(parents=True, exist_ok=True)
    substations.to_parquet(data_dir / "substations.parquet", index=False, compression="zstd")
    consumers.to_parquet(data_dir / "consumers.parquet", index=False, compression="zstd")
    weather.to_parquet(data_dir / "weather.parquet", index=False, compression="zstd")
    paths = generate_all_profiles(consumers, weather, data_dir / "profiles")
    elapsed = time.perf_counter() - started
    peak_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "elapsed_sec": elapsed,
        "peak_rss_mb": peak_kb / 1024,
        "n_profiles": len(paths),
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    result = build_all(root / "data" / "raw")
    print(f"elapsed: {result['elapsed_sec']:.1f}s, peak RSS: {result['peak_rss_mb']:.0f} MB, files: {result['n_profiles']}")
