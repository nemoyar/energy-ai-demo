"""Векторизованная генерация базовых (чистых) профилей P, Q, U по одной ТП."""

from pathlib import Path

import numpy as np
import pandas as pd

from config import (
    IZHS_ELECTRIC_HEATER_PROB,
    MSB_ROUND_THE_CLOCK_PROB,
    PARQUET_COMPRESSION,
    SEGMENT_SPECS,
    SEED,
    timestamps,
)

NOMINAL_VOLTAGE_V = 230.0


def _gaussian(hour_float: np.ndarray, center: float, sigma: float) -> np.ndarray:
    return np.exp(-0.5 * ((hour_float - center) / sigma) ** 2)


def _smooth_indicator(steps: np.ndarray, start: int, end: int, window: int = 5) -> np.ndarray:
    """Индикатор окна по шагу дня (0–47), повторяющийся каждый день."""
    step_of_day = steps % 48
    curve = ((step_of_day >= start) & (step_of_day < end)).astype(np.float64)
    kernel = np.ones(window) / window
    smoothed = np.convolve(curve, kernel, mode="same")
    # np.convolve с mode='same' затухает на краях массива — восстанавливаем периодичность.
    for edge in range(window // 2):
        smoothed[edge] = curve[edge]
        smoothed[-1 - edge] = curve[-1 - edge]
    return smoothed


def _household_profiles(
    rng: np.random.Generator,
    n: int,
    hour_float: np.ndarray,
    is_weekend: np.ndarray,
    temp_c: np.ndarray,
    is_izhs: bool,
) -> np.ndarray:
    morning = _gaussian(hour_float, 8.0, 1.2)
    evening = _gaussian(hour_float, 19.5, 1.6)
    weekend_factor = np.where(is_weekend, 0.85, 1.0)
    base = rng.uniform(0.25, 0.45, size=n)[:, None]
    amp_morning = rng.uniform(0.6, 1.2, size=n)[:, None]
    amp_evening = rng.uniform(0.8, 1.4, size=n)[:, None]
    profiles = (base + amp_morning * morning + amp_evening * evening) * weekend_factor
    if is_izhs:
        has_heater = rng.random(n) < IZHS_ELECTRIC_HEATER_PROB
        heater_kw = np.where(has_heater, rng.uniform(1.5, 3.0, size=n), 0.0)[:, None]
        cold_factor = np.clip((5.0 - temp_c) / 5.0, 0.0, 1.0)
        profiles = profiles + heater_kw * cold_factor
    return profiles


def _msb_profiles(
    rng: np.random.Generator,
    contract_kw: np.ndarray,
    steps: np.ndarray,
    is_weekend: np.ndarray,
) -> np.ndarray:
    work_curve = _smooth_indicator(steps, 16, 40)  # 08:00-20:00 в получасовых шагах
    round_the_clock = rng.random(len(contract_kw)) < MSB_ROUND_THE_CLOCK_PROB
    weekend_factor = np.where(
        is_weekend[None, :], np.where(round_the_clock[:, None], 1.0, 0.35), 1.0
    )
    level = (rng.uniform(0.25, 0.55, size=len(contract_kw)) * contract_kw)[:, None]
    return level * work_curve * weekend_factor


def _prom_profiles(
    rng: np.random.Generator,
    contract_kw: np.ndarray,
    steps: np.ndarray,
) -> np.ndarray:
    shift_type = rng.integers(0, 3, size=len(contract_kw))
    one_shift = _smooth_indicator(steps, 16, 40)  # 08:00-20:00
    two_shifts = _smooth_indicator(steps, 12, 44)  # 06:00-22:00
    base = np.where(
        shift_type == 2,
        rng.uniform(0.35, 0.5, size=len(contract_kw)),
        0.0,
    )
    amp = np.where(
        shift_type == 2,
        rng.uniform(0.3, 0.45, size=len(contract_kw)),
        rng.uniform(0.55, 0.85, size=len(contract_kw)),
    )
    curve = np.where(shift_type[:, None] == 1, two_shifts, one_shift)
    return (base[:, None] + amp[:, None] * curve) * contract_kw[:, None]


def generate_tp_profiles(
    consumers_tp: pd.DataFrame, weather: pd.DataFrame, tp_index: int
) -> pd.DataFrame:
    """Чистые профили P/Q/U для одной ТП: векторизация, без циклов по строкам."""
    rng = np.random.default_rng(SEED + 100 + tp_index)
    n = len(consumers_tp)
    ts = timestamps()
    steps = np.arange(len(ts))
    hour_float = (steps % 48) / 2.0
    day_index = steps // 48
    is_weekend = (day_index % 7) >= 5  # 2026-06-01 — понедельник
    temp_c = weather["temp_c"].to_numpy(dtype=np.float64)

    p = np.empty((n, len(ts)), dtype=np.float64)
    segments = consumers_tp["segment"].to_numpy()
    for segment in ("mkd", "izhs", "msb", "prom"):
        mask = segments == segment
        if not mask.any():
            continue
        if segment == "mkd":
            p[mask] = _household_profiles(
                rng, int(mask.sum()), hour_float, is_weekend, temp_c, is_izhs=False
            )
        elif segment == "izhs":
            p[mask] = _household_profiles(
                rng, int(mask.sum()), hour_float, is_weekend, temp_c, is_izhs=True
            )
        elif segment == "msb":
            p[mask] = _msb_profiles(
                rng, consumers_tp.loc[mask, "contract_kw"].to_numpy(dtype=np.float64),
                steps, is_weekend,
            )
        else:
            p[mask] = _prom_profiles(
                rng, consumers_tp.loc[mask, "contract_kw"].to_numpy(dtype=np.float64), steps
            )
    p = p * rng.normal(1.0, 0.05, size=p.shape)
    p = np.clip(p, 0.0, None)

    tan_phi = np.empty(n, dtype=np.float64)
    for segment, spec in SEGMENT_SPECS.items():
        mask = segments == segment
        lo, hi = spec["tan_phi_range"]
        tan_phi[mask] = rng.uniform(lo, hi, size=int(mask.sum()))
    q = p * tan_phi[:, None] * (1.0 + rng.normal(0.0, 0.08, size=p.shape))
    q = np.clip(q, 0.0, None)

    feeders = consumers_tp["feeder_id"].to_numpy()
    dip = np.zeros((n, len(ts)), dtype=np.float64)
    for feeder_id in (1, 2, 3, 4):
        feeder_mask = feeders == feeder_id
        if not feeder_mask.any():
            continue
        feeder_load = p[feeder_mask].sum(axis=0)
        peak = feeder_load.max()
        if peak > 0:
            dip[feeder_mask] = 6.0 * (feeder_load / peak)
    phase_line = consumers_tp["phase_line"].to_numpy()
    u_a = np.full((n, len(ts)), np.nan, dtype=np.float64)
    u_b = np.full((n, len(ts)), np.nan, dtype=np.float64)
    u_c = np.full((n, len(ts)), np.nan, dtype=np.float64)
    for phase, target in (("A", u_a), ("B", u_b), ("C", u_c)):
        mask = (phase_line == phase) | (phase_line == "ABC")
        if not mask.any():
            continue
        offsets = rng.normal(0.0, 1.2, size=int(mask.sum()))[:, None]
        values = (
            NOMINAL_VOLTAGE_V
            - dip[mask]
            + offsets
            + rng.normal(0.0, 1.2, size=(int(mask.sum()), len(ts)))
        )
        target[mask] = np.clip(values, 210.0, 248.0)

    return pd.DataFrame(
        {
            "consumer_id": pd.Categorical(np.repeat(consumers_tp["consumer_id"].to_numpy(), len(ts))),
            "timestamp": np.tile(ts, n),
            "p_kw": p.reshape(-1).astype(np.float32),
            "q_kvar": q.reshape(-1).astype(np.float32),
            "u_a": u_a.reshape(-1).astype(np.float32),
            "u_b": u_b.reshape(-1).astype(np.float32),
            "u_c": u_c.reshape(-1).astype(np.float32),
        }
    )


def generate_all_profiles(
    consumers: pd.DataFrame, weather: pd.DataFrame, out_dir: Path
) -> list[Path]:
    """Генерация и запись профилей строго по одной ТП за раз."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for tp_index, tp_id in enumerate(sorted(consumers["tp_id"].unique())):
        df = generate_tp_profiles(consumers[consumers["tp_id"] == tp_id], weather, tp_index)
        path = out_dir / f"{tp_id}.parquet"
        df.to_parquet(path, index=False, compression=PARQUET_COMPRESSION)
        paths.append(path)
    return paths
