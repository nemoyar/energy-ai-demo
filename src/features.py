"""Извлечение признаков по профилям, погоде, событиям и вводам ТП (Этап 3).

Строго по одной ТП за раз. anomalies_truth.parquet здесь не читается.
Окно задаётся параметрами start_ts/end_ts: train — 2026-06-15..2026-09-30,
active — 2026-10-01..2026-11-27.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from config import PARQUET_COMPRESSION

NIGHT_STEPS = np.arange(0, 10)  # 00:00–05:00
DAY_STEPS = np.arange(16, 44)  # 08:00–22:00
WORK_STEPS = np.arange(16, 40)  # 08:00–20:00


def _matrix(raw: pd.DataFrame, column: str, consumer_ids: np.ndarray, n_steps: int) -> np.ndarray:
    ordered = raw.sort_values(["consumer_id", "timestamp"])
    sorted_ids = list(ordered["consumer_id"].unique())
    values = ordered[column].to_numpy(dtype=np.float64).reshape(len(sorted_ids), n_steps)
    position = {cid: i for i, cid in enumerate(sorted_ids)}
    return values[[position[cid] for cid in consumer_ids]]


def _max_flatline_run(p_row: np.ndarray) -> int:
    """Максимальная серия подряд одинаковых или нулевых значений (в часах)."""
    if len(p_row) == 0:
        return 0
    changes = np.flatnonzero(np.diff(p_row) != 0)
    boundaries = np.concatenate(([-1], changes, [len(p_row) - 1]))
    run_lengths = np.diff(boundaries)
    return int(run_lengths.max() * 0.5) if len(run_lengths) else 0


def _weekly_means(p_row: np.ndarray) -> np.ndarray:
    width = 7 * 48
    chunks = [p_row[i : i + width].mean() for i in range(0, len(p_row), width)]
    return np.asarray(chunks, dtype=np.float64)


def extract_features_tp(
    tp_id: str,
    consumers_tp: pd.DataFrame,
    raw_profile: pd.DataFrame,
    weather: pd.DataFrame,
    events: pd.DataFrame,
    tp_input: pd.DataFrame | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> pd.DataFrame:
    """Признаки потребителей одной ТП в заданном окне."""
    window = raw_profile[
        (raw_profile["timestamp"] >= start_ts) & (raw_profile["timestamp"] <= end_ts)
    ]
    consumer_ids = consumers_tp["consumer_id"].to_numpy()
    n_steps = int(window["timestamp"].nunique())
    if n_steps == 0:
        raise ValueError(f"Пустое окно для {tp_id}: {start_ts}..{end_ts}")
    ts = pd.date_range(start_ts, periods=n_steps, freq="30min").to_numpy()
    weather_window = weather[
        (weather["timestamp"] >= start_ts) & (weather["timestamp"] <= end_ts)
    ].sort_values("timestamp")
    temp_c = weather_window["temp_c"].to_numpy(dtype=np.float64)

    p = _matrix(window, "p_kw", consumer_ids, n_steps)
    u_stack = np.stack(
        [_matrix(window, f"u_{phase.lower()}", consumer_ids, n_steps) for phase in ("A", "B", "C")],
        axis=2,
    )
    step_of_day = np.arange(n_steps) % 48
    night_mask = np.isin(step_of_day, NIGHT_STEPS)
    day_mask = np.isin(step_of_day, DAY_STEPS)

    baseline = p[:, :1440].mean(axis=1)
    recent = p[:, -672:].mean(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        p_ratio = np.where(baseline > 0, recent / baseline, 1.0)
    weekly = np.stack([_weekly_means(row) for row in p])
    p_drop_max = np.clip((baseline[:, None] - weekly).max(axis=1) / np.where(baseline > 0, baseline, 1.0) * 100.0, 0.0, None)
    # Скользящие 14-дневные окна: худшее окно независимо от даты аномалии.
    window_14d = 14 * 48
    first_14d = p[:, :window_14d].mean(axis=1)
    kernel = np.ones(window_14d) / window_14d
    p_ratio_min_14d = np.empty(len(consumer_ids), dtype=np.float64)
    zero_share_max_14d = np.empty(len(consumer_ids), dtype=np.float64)
    for i, row in enumerate(p):
        p_ratio_min_14d[i] = np.convolve(row, kernel, mode="valid").min() / first_14d[i] if first_14d[i] > 0 else 1.0
        zero_share_max_14d[i] = np.convolve((row == 0.0).astype(np.float64), np.ones(window_14d), mode="valid").max() / window_14d

    temp_corr = np.zeros(len(consumer_ids), dtype=np.float64)
    for i, row in enumerate(p):
        if row.std() > 0 and temp_c.std() > 0:
            temp_corr[i] = np.corrcoef(row, temp_c)[0, 1]

    u_active = ~np.isnan(u_stack)
    u_min = np.nanmin(u_stack, axis=(1, 2))
    u_mean = np.nanmean(u_stack, axis=(1, 2))
    u_below = ((u_stack < 207.0) & u_active).sum(axis=(1, 2)) / u_active.sum(axis=(1, 2))

    feeders = consumers_tp["feeder_id"].to_numpy()
    phase_lines = consumers_tp["phase_line"].to_numpy()
    tp_u_mean = float(np.nanmean(u_stack))
    feeder_phase_drop = np.zeros(len(consumer_ids), dtype=np.float64)
    for feeder_id in np.unique(feeders):
        for phase_line in np.unique(phase_lines):
            mask = (feeders == feeder_id) & (phase_lines == phase_line)
            if mask.any():
                feeder_phase_drop[mask] = tp_u_mean - float(np.nanmean(u_stack[mask]))

    events_window = events[
        (events["tp_id"] == tp_id)
        & (events["timestamp"] >= start_ts)
        & (events["timestamp"] <= end_ts)
    ]
    event_counts: dict[str, dict[str, int]] = {}
    for row in events_window.itertuples():
        counts = event_counts.setdefault(row.consumer_id, {"magnet_case": 0, "other": 0})
        if row.event_type in ("magnet", "case_open"):
            counts["magnet_case"] += 1
        else:
            counts["other"] += 1

    tp_imbalance_mean = np.full(len(consumer_ids), np.nan, dtype=np.float64)
    tp_imbalance_delta = np.full(len(consumer_ids), np.nan, dtype=np.float64)
    if tp_input is not None:
        tp_window = tp_input[
            (tp_input["timestamp"] >= start_ts) & (tp_input["timestamp"] <= end_ts)
        ].sort_values("timestamp")
        if len(tp_window) > 0:
            tp_imbalance_mean[:] = tp_window["imbalance_pct"].mean()
            first_half = tp_window.iloc[: len(tp_window) // 2]
            second_half = tp_window.iloc[len(tp_window) // 2 :]
            tp_imbalance_delta[:] = second_half["imbalance_pct"].mean() - first_half["imbalance_pct"].mean()

    p_p95 = np.percentile(p, 95, axis=1)
    features = pd.DataFrame(
        {
            "consumer_id": consumer_ids,
            "tp_id": tp_id,
            "segment": consumers_tp["segment"].to_numpy(),
            "phases": consumers_tp["phases"].to_numpy(),
            "contract_kw": consumers_tp["contract_kw"].to_numpy(dtype=np.float64),
            "p_mean": p.mean(axis=1),
            "p_std": p.std(axis=1),
            "p_p95": p_p95,
            "p_min": p.min(axis=1),
            "load_factor": np.where(p_p95 > 0, p.mean(axis=1) / p_p95, 0.0),
            "night_to_day_ratio": np.where(
                p[:, day_mask].mean(axis=1) > 0,
                p[:, night_mask].mean(axis=1) / p[:, day_mask].mean(axis=1),
                0.0,
            ),
            "flatline_hours": [_max_flatline_run(row) for row in p],
            "zero_share": (p == 0.0).mean(axis=1),
            "p_ratio_to_baseline": p_ratio,
            "p_drop_max_pct": p_drop_max,
            "p_ratio_min_14d": p_ratio_min_14d,
            "zero_share_max_14d": zero_share_max_14d,
            "temp_corr": temp_corr,
            "u_min": u_min,
            "u_mean": u_mean,
            "u_below_207_share": u_below,
            "feeder_phase_u_drop_v": feeder_phase_drop,
            "tp_imbalance_mean_pct": tp_imbalance_mean,
            "tp_imbalance_delta_pct": tp_imbalance_delta,
            "cnt_magnet_case": [event_counts.get(cid, {}).get("magnet_case", 0) for cid in consumer_ids],
            "cnt_other_events": [event_counts.get(cid, {}).get("other", 0) for cid in consumer_ids],
            "utilization_ratio": p_p95 / consumers_tp["contract_kw"].to_numpy(dtype=np.float64),
        }
    )
    return features


def build_features(
    raw_dir: Path,
    processed_dir: Path,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> pd.DataFrame:
    """Признаки для всех ТП в заданном окне; загрузка профилей по одной ТП."""
    substations = pd.read_parquet(raw_dir / "substations.parquet")
    consumers = pd.read_parquet(raw_dir / "consumers.parquet")
    weather = pd.read_parquet(raw_dir / "weather.parquet")
    events = pd.read_parquet(processed_dir / "events.parquet")
    tp_inputs_path = processed_dir / "tp_inputs.parquet"
    tp_inputs = pd.read_parquet(tp_inputs_path) if tp_inputs_path.exists() else None
    frames = []
    for row in substations.itertuples():
        tp_input = (
            tp_inputs[tp_inputs["tp_id"] == row.tp_id] if tp_inputs is not None and row.has_input_meter else None
        )
        frames.append(
            extract_features_tp(
                row.tp_id,
                consumers[consumers["tp_id"] == row.tp_id],
                pd.read_parquet(processed_dir / "profiles" / f"{row.tp_id}.parquet"),
                weather,
                events,
                tp_input,
                start_ts,
                end_ts,
            )
        )
    return pd.concat(frames, ignore_index=True)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, compression=PARQUET_COMPRESSION)
