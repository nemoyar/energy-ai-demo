"""Привязка ТП к реальным улицам OpenStreetMap через Overpass API (без ключа).

Запрос: жилые улицы (highway=residential) в bounding box города, ответ —
центры сегментов улиц. Результат кэшируется в JSON, повторный запуск
не ходит в сеть. При недоступности API вызывающий код использует fallback.
"""

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "energy-ai-demo/0.1 (dev-admin@local)"

# Город: (min_lat, min_lon, max_lat, max_lon)
CITY_BBOX = {
    "Чебоксары": (56.10, 47.20, 56.19, 47.32),
    "Новочебоксарск": (56.06, 47.44, 56.13, 47.52),
    "Канаш": (55.78, 47.45, 55.89, 47.58),
    "Ядрин": (55.65, 47.15, 55.74, 47.25),
}


def fetch_city_streets(city: str, timeout: int = 60) -> list[tuple[float, float]]:
    """Центры реальных жилых улиц города, отсортированные для детерминизма."""
    min_lat, min_lon, max_lat, max_lon = CITY_BBOX[city]
    query = (
        f'[out:json][timeout:50];'
        f'way["highway"="residential"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'out center 300;'
    )
    request = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    centers = [
        (float(element["center"]["lat"]), float(element["center"]["lon"]))
        for element in payload.get("elements", [])
        if "center" in element
    ]
    return sorted(centers)


def load_or_fetch_streets(cache_path: Path, pause: float = 1.0) -> dict[str, list[tuple[float, float]]]:
    """Кэш из JSON, иначе запрос к Overpass по всем городам с паузой между ними."""
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        return {city: [(float(lat), float(lon)) for lat, lon in points] for city, points in cached.items()}
    streets: dict[str, list[tuple[float, float]]] = {}
    for city in CITY_BBOX:
        streets[city] = fetch_city_streets(city)
        time.sleep(pause)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps({city: [[lat, lon] for lat, lon in points] for city, points in streets.items()},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    return streets
