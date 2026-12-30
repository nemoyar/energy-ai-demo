"""Генерация топологии сети: ТП, потребители, погода (Этап 1)."""

from pathlib import Path

import numpy as np
import pandas as pd

from config import (
    CITIES,
    CITY_ANCHOR_JITTER_DEG,
    CITY_ANCHORS,
    CITY_COORD_SPREAD_DEG,
    CITY_LON_OFFSET_RANGE,
    IZHS_THREE_PHASE_PROB,
    MSB_NAMES,
    N_FEEDERS_PER_TP,
    N_TP_10KV,
    PARQUET_COMPRESSION,
    PHASES,
    PROM_NAMES,
    SEGMENT_ORDER,
    SEGMENT_SPECS,
    START,
    STREETS_BY_CITY,
    TP_10KV_NOMINAL_POWER_KVA,
    TP_NOMINAL_POWER_KVA,
    timestamps,
)


def _rng(seed_offset: int) -> np.random.Generator:
    from config import SEED

    return np.random.default_rng(SEED + seed_offset)


def generate_substations(
    street_centers: dict[str, list[tuple[float, float]]] | None = None,
) -> pd.DataFrame:
    """20 ТП: города по spec, первые 4 — 10 кВ (промзона).

    Если заданы центры реальных улиц OSM, ТП ставится на случайную улицу
    города (с малым джиттером). Без них — fallback на якоря/центры городов.
    """
    rng = _rng(1)
    # Ровно 80% ТП (16 из 20) со сверочным счётчиком на вводе.
    input_meter_flags = np.array([True] * 16 + [False] * 4)
    rng.shuffle(input_meter_flags)
    rows = []
    tp_index = 0
    for city, ((lat0, lon0), count) in CITIES.items():
        anchors = CITY_ANCHORS.get(city)
        streets = (street_centers or {}).get(city) or []
        for local_index in range(count):
            tp_index += 1
            is_10kv = tp_index <= N_TP_10KV
            if streets:
                lat0, lon0 = streets[int(rng.integers(0, len(streets)))]
                lat = lat0 + rng.uniform(-0.002, 0.002)
                lon = lon0 + rng.uniform(-0.002, 0.002)
            elif anchors is not None:
                anchor_lat, anchor_lon = anchors[local_index % len(anchors)]
                lat = anchor_lat + rng.uniform(-CITY_ANCHOR_JITTER_DEG, CITY_ANCHOR_JITTER_DEG)
                lon = anchor_lon + rng.uniform(-CITY_ANCHOR_JITTER_DEG, CITY_ANCHOR_JITTER_DEG)
            else:
                lat = lat0 + rng.uniform(-CITY_COORD_SPREAD_DEG, CITY_COORD_SPREAD_DEG)
                lon = lon0 + rng.uniform(*CITY_LON_OFFSET_RANGE[city])
            rows.append(
                {
                    "tp_id": f"TP-{tp_index:03d}",
                    "city": city,
                    "lat": np.float32(lat),
                    "lon": np.float32(lon),
                    "voltage_kv": np.float32(10.0 if is_10kv else 0.4),
                    "nominal_power_kva": int(
                        rng.choice(
                            TP_10KV_NOMINAL_POWER_KVA if is_10kv else TP_NOMINAL_POWER_KVA
                        )
                    ),
                    "has_input_meter": bool(input_meter_flags[tp_index - 1]),
                }
            )
    return pd.DataFrame(rows)


def _distribute(total: int, bins: int, rng: np.random.Generator) -> np.ndarray:
    """Равномерное распределение total по bins с перестановкой остатков."""
    base, extra = divmod(total, bins)
    counts = np.full(bins, base, dtype=int)
    counts[:extra] += 1
    rng.shuffle(counts)
    return counts


def _address(rng: np.random.Generator, city: str, segment: str) -> str:
    streets = STREETS_BY_CITY[city]
    house = int(rng.integers(1, 120))
    address = f"{rng.choice(streets)}, д. {house}"
    if segment == "mkd":
        address += f", кв. {int(rng.integers(1, 180))}"
    return address


def _consumer_name(rng: np.random.Generator, segment: str, index: int) -> str:
    if segment == "msb":
        return f'ООО «{MSB_NAMES[index % len(MSB_NAMES)]}»'
    if segment == "prom":
        return f'АО «{PROM_NAMES[index % len(PROM_NAMES)]}»'
    return "Житель МКД" if segment == "mkd" else "Житель ИЖС"


def generate_consumers(substations: pd.DataFrame) -> pd.DataFrame:
    """2 500 потребителей: пром — только на 10 кВ, остальные — только на 0,4 кВ."""
    rng = _rng(2)
    tp_10kv = substations.loc[substations["voltage_kv"] == 10.0, "tp_id"].to_numpy()
    tp_04 = substations.loc[substations["voltage_kv"] == 0.4, "tp_id"].to_numpy()
    city_by_tp = dict(zip(substations["tp_id"], substations["city"]))

    rows = []
    consumer_index = 0
    for segment in SEGMENT_ORDER:
        spec = SEGMENT_SPECS[segment]
        tp_pool = tp_10kv if segment == "prom" else tp_04
        counts = _distribute(spec["count"], len(tp_pool), rng)
        seg_index = 0
        for tp_id, count in zip(tp_pool, counts):
            for _ in range(int(count)):
                consumer_index += 1
                seg_index += 1
                if segment == "mkd":
                    phases = 1
                    phase_line = str(rng.choice(PHASES))
                elif segment == "izhs":
                    phases = 3 if rng.random() < IZHS_THREE_PHASE_PROB else 1
                    phase_line = "ABC" if phases == 3 else str(rng.choice(PHASES))
                else:
                    phases = 3
                    phase_line = "ABC"
                lo, hi = spec["contract_kw"]
                rows.append(
                    {
                        "consumer_id": f"C-{consumer_index:04d}",
                        "tp_id": tp_id,
                        "feeder_id": int(rng.integers(1, N_FEEDERS_PER_TP + 1)),
                        "segment": segment,
                        "name": _consumer_name(rng, segment, seg_index),
                        "address": _address(rng, city_by_tp[tp_id], segment),
                        "phases": phases,
                        "phase_line": phase_line,
                        "voltage_kv": np.float32(10.0 if segment == "prom" else 0.4),
                        "contract_kw": int(rng.uniform(lo, hi)),
                        "tan_phi_limit": (
                            np.float32(spec["tan_phi_limit"])
                            if spec["tan_phi_limit"] is not None
                            else np.float32(np.nan)
                        ),
                        "meter_model": str(rng.choice(spec["meters"])),
                        "poll_freq_days": int(spec["poll_freq_days"]),
                    }
                )
    return pd.DataFrame(rows)


def generate_weather() -> pd.DataFrame:
    """8 640 получасовых строк: сезонный тренд + суточный ход + шум."""
    rng = _rng(3)
    ts = timestamps()
    day_index = np.arange(len(ts)) // 48
    # Контрольные точки сезонного тренда по дням: июнь -> ноябрь.
    control_days = np.array([0, 30, 60, 90, 120, 150, 179], dtype=float)
    control_temps = np.array([24.0, 25.0, 23.0, 17.0, 9.0, 1.0, -2.0])
    seasonal = np.interp(day_index.astype(float), control_days, control_temps)
    hour_float = (np.arange(len(ts)) % 48) / 2.0
    diurnal = 3.5 * np.sin(2.0 * np.pi * (hour_float - 9.0) / 24.0)
    temp_c = seasonal + diurnal + rng.normal(0.0, 1.2, size=len(ts))
    temp_c = np.clip(temp_c, -20.0, 35.0).astype(np.float32)
    # Плавная облачность: случайный walk с регрессией к среднему.
    cloud_raw = rng.normal(0.0, 1.0, size=len(ts))
    cloud = np.empty(len(ts), dtype=np.float64)
    level = 0.0
    for i, value in enumerate(cloud_raw):
        level = 0.92 * level + 0.08 * value
        cloud[i] = level
    cloudiness = np.clip(0.5 + 0.35 * cloud, 0.0, 1.0).astype(np.float32)
    return pd.DataFrame(
        {"timestamp": ts, "temp_c": temp_c, "cloudiness": cloudiness}
    )


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, compression=PARQUET_COMPRESSION)


def save_topology(data_dir: Path) -> dict[str, Path]:
    """Генерация и запись substations/consumers/weather в data/raw/."""
    substations = generate_substations()
    consumers = generate_consumers(substations)
    weather = generate_weather()
    paths = {
        "substations": data_dir / "substations.parquet",
        "consumers": data_dir / "consumers.parquet",
        "weather": data_dir / "weather.parquet",
    }
    _write_parquet(substations, paths["substations"])
    _write_parquet(consumers, paths["consumers"])
    _write_parquet(weather, paths["weather"])
    return paths
