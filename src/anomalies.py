"""Этап 2: инъекция аномалий, события, вводы ТП и архив актов.

Обработка строго по одной ТП за раз: сырой профиль загружается, аномалии
накладываются на numpy-массивы (n_consumers x N_STEPS), результат пишется
в data/processed/profiles/TP-XXX.parquet.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from config import PARQUET_COMPRESSION, SEED, timestamps

TARIFF_RUB_PER_KWH = 4.8
HIST_START_DAY = 14  # 2026-06-15
HIST_END_DAY = 121  # 2026-09-30
ACTIVE_START_DAY = 122  # 2026-10-01
ACTIVE_LAST_START_DAY = 157  # 2026-11-15
LAST_DAY = 179  # 2026-11-27
WORK_START_STEP = 16  # 08:00
WORK_END_STEP = 40  # 20:00
MINING_TAN_PHI = 0.15
HIDDEN_TAN_PHI = 0.2


def _rng() -> np.random.Generator:
    return np.random.default_rng(SEED + 200)


def _pick_without_replacement(
    rng: np.random.Generator, pool: pd.DataFrame, count: int, used: set[str]
) -> list[dict]:
    available = [row for row in pool.itertuples() if row.consumer_id not in used]
    if len(available) < count:
        raise ValueError(f"Недостаточно потребителей: нужно {count}, доступно {len(available)}")
    chosen = rng.choice(len(available), size=count, replace=False)
    picked = [available[int(i)] for i in chosen]
    for row in picked:
        used.add(row.consumer_id)
    return picked


def _case(
    rng: np.random.Generator,
    row,
    anomaly_type: str,
    is_historical: bool,
    duration_days: int,
) -> dict:
    if is_historical:
        start_day = int(rng.integers(HIST_START_DAY, HIST_END_DAY - duration_days + 1))
        end_day = min(start_day + duration_days - 1, HIST_END_DAY)
    else:
        start_day = int(rng.integers(ACTIVE_START_DAY, ACTIVE_LAST_START_DAY + 1))
        end_day = min(start_day + duration_days - 1, LAST_DAY)
    return {
        "consumer_id": row.consumer_id,
        "tp_id": row.tp_id,
        "segment": row.segment,
        "anomaly_type": anomaly_type,
        "is_historical": is_historical,
        "start_idx": start_day * 48,
        "end_idx": end_day * 48 + 47,
        "feeder_id": int(row.feeder_id),
        "phase_line": row.phase_line,
        "phases": int(row.phases),
    }


DURATION_RANGE = {
    "mining": (10, 30),
    "magnet": (10, 45),
    "nabros": (10, 45),
    "meter_fault": (7, 30),
}
# Исторические кейсы (350): обучение ML на Этапе 3.
HIST_COUNTS = {
    ("mining", "izhs"): 47,
    ("mining", "msb"): 13,
    ("magnet", "mkd"): 62,
    ("magnet", "izhs"): 42,
    ("magnet", "msb"): 16,
    ("nabros", "izhs"): 47,
    ("nabros", "msb"): 13,
    ("meter_fault", "mkd"): 89,
    ("meter_fault", "izhs"): 21,
}
# Активные кейсы (50): целевые для дашборда. Magnet — раунд-робин по ТП.
ACTIVE_COUNTS = {
    ("mining", "izhs"): 8,
    ("mining", "msb"): 3,
    ("nabros", "izhs"): 8,
    ("nabros", "msb"): 3,
    ("meter_fault", "mkd"): 6,
    ("meter_fault", "izhs"): 3,
}
ACTIVE_MAGNET_COUNT = 19


def select_anomaly_cases(consumers: pd.DataFrame) -> list[dict]:
    """460 кейсов: 400 по Процессу 1 (350 исторических / 50 активных) + 60 реактив."""
    rng = _rng()
    used: set[str] = set()
    by_segment = {seg: consumers[consumers["segment"] == seg] for seg in ("mkd", "izhs", "msb", "prom")}
    cases: list[dict] = []

    def pick(
        anomaly_type: str, segment: str, count: int, is_historical: bool, duration: int | None = None
    ) -> None:
        if duration is None:
            lo, hi = DURATION_RANGE[anomaly_type]
            duration = int(rng.integers(lo, hi + 1))
        for row in _pick_without_replacement(rng, by_segment[segment], count, used):
            cases.append(_case(rng, row, anomaly_type, is_historical, duration))

    # Активные magnet — раунд-робин по ТП, чтобы сигнал дисбаланса был на каждой ТП.
    pool = consumers[consumers["segment"].isin(["mkd", "izhs", "msb"])]
    tp_ids = sorted(pool["tp_id"].unique())
    per_tp = ACTIVE_MAGNET_COUNT // len(tp_ids)
    remainder = ACTIVE_MAGNET_COUNT % len(tp_ids)
    for tp_index, tp_id in enumerate(tp_ids):
        need = per_tp + (1 if tp_index < remainder else 0)
        if need:
            for row in _pick_without_replacement(rng, pool[pool["tp_id"] == tp_id], need, used):
                cases.append(_case(rng, row, "magnet", False, 14))

    for (anomaly_type, segment), count in ACTIVE_COUNTS.items():
        pick(anomaly_type, segment, count, False)
    for (anomaly_type, segment), count in HIST_COUNTS.items():
        pick(anomaly_type, segment, count, True)

    # Реактив: 45 msb + 15 prom, последние 60-90 дней.
    for segment, count, tan_range in (
        ("msb", 45, (0.48, 0.85)),
        ("prom", 15, (0.50, 0.90)),
    ):
        for row in _pick_without_replacement(rng, by_segment[segment], count, used):
            start_day = LAST_DAY - int(rng.integers(60, 91))
            cases.append(
                {
                    "consumer_id": row.consumer_id,
                    "tp_id": row.tp_id,
                    "segment": segment,
                    "anomaly_type": "reactive_violation",
                    "is_historical": False,
                    "start_idx": start_day * 48,
                    "end_idx": LAST_DAY * 48 + 47,
                    "feeder_id": int(row.feeder_id),
                    "phase_line": row.phase_line,
                    "phases": int(row.phases),
                    "target_tan_phi": float(rng.uniform(*tan_range)),
                }
            )
    return cases


def select_vacations(consumers: pd.DataFrame, used: set[str]) -> list[dict]:
    """20 честных «отпусков» у mkd: падение до ~0.05 кВт без событий и дисбаланса."""
    rng = _rng()
    pool = consumers[(consumers["segment"] == "mkd") & (~consumers["consumer_id"].isin(used))]
    vacations = []
    for row in _pick_without_replacement(rng, pool, 20, used):
        duration_days = int(rng.integers(10, 15))
        start_day = int(rng.integers(10, LAST_DAY - duration_days + 1))
        vacations.append(
            {
                "consumer_id": row.consumer_id,
                "tp_id": row.tp_id,
                "start_idx": start_day * 48,
                "end_idx": (start_day + duration_days - 1) * 48 + 47,
            }
        )
    return vacations


def _phase_targets(phase_line: str) -> tuple[str, ...]:
    return ("A", "B", "C") if phase_line == "ABC" else (phase_line,)


def _dip_neighbors(
    rng: np.random.Generator,
    u: dict[str, np.ndarray],
    feeders: np.ndarray,
    phase_lines: np.ndarray,
    feeder_id: int,
    phase_line: str,
    start_idx: int,
    end_idx: int,
    dip_lo: float,
    dip_hi: float,
    exclude: int,
) -> None:
    """Просадка напряжения у соседей на том же фидере и фазе."""
    for row_idx in range(len(feeders)):
        if row_idx == exclude or int(feeders[row_idx]) != feeder_id:
            continue
        if phase_line == "ABC":
            phases = _phase_targets(str(phase_lines[row_idx]))
        else:
            if phase_line not in _phase_targets(str(phase_lines[row_idx])):
                continue
            phases = (phase_line,)
        dip = rng.uniform(dip_lo, dip_hi)
        for phase in phases:
            u[phase][row_idx, start_idx : end_idx + 1] -= dip


def process_tp(
    tp_id: str,
    consumers_tp: pd.DataFrame,
    raw: pd.DataFrame,
    cases: list[dict],
    vacations: list[dict],
    has_input_meter: bool,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame | None, list[dict], list[dict]]:
    """Инъекция аномалий в профиль одной ТП. Возвращает профиль, ввод, события, truth-строки."""
    n = len(consumers_tp)
    n_steps = int(raw["timestamp"].nunique())
    ts = pd.date_range(raw["timestamp"].min(), periods=n_steps, freq="30min").to_numpy()
    consumer_ids = consumers_tp["consumer_id"].to_numpy()
    row_of = {cid: i for i, cid in enumerate(consumer_ids)}
    feeders = consumers_tp["feeder_id"].to_numpy()
    phase_lines = consumers_tp["phase_line"].to_numpy()

    def _matrix(column: str) -> np.ndarray:
        ordered = raw.sort_values(["consumer_id", "timestamp"])
        sorted_ids = list(ordered["consumer_id"].unique())
        values = ordered[column].to_numpy(dtype=np.float64).reshape(len(sorted_ids), n_steps)
        position = {cid: i for i, cid in enumerate(sorted_ids)}
        return values[[position[cid] for cid in consumer_ids]]

    p = _matrix("p_kw")
    q = _matrix("q_kvar")
    u = {phase: _matrix(f"u_{phase.lower()}") for phase in ("A", "B", "C")}
    hidden_p = np.zeros(n_steps, dtype=np.float64)
    hidden_q = np.zeros(n_steps, dtype=np.float64)
    events: list[dict] = []
    truth: list[dict] = []

    for case in cases:
        if case["tp_id"] != tp_id:
            continue
        idx = row_of[case["consumer_id"]]
        sl = slice(case["start_idx"], case["end_idx"] + 1)
        length = case["end_idx"] - case["start_idx"] + 1
        kind = case["anomaly_type"]
        hidden_kwh = 0.0
        if kind == "mining":
            power = float(rng.uniform(3.5, 12.0))
            added = power * (1.0 + rng.normal(0.0, 0.03, size=length))
            p[idx, sl] += added
            q[idx, sl] += added * MINING_TAN_PHI
            hidden_kwh = float(added.sum() * 0.5)
            dip = float(rng.uniform(4.0, 9.0))
            for phase in _phase_targets(case["phase_line"]):
                u[phase][idx, sl] -= dip
            _dip_neighbors(
                rng, u, feeders, phase_lines, case["feeder_id"], case["phase_line"],
                case["start_idx"], case["end_idx"], 2.0, 5.0, idx,
            )
        elif kind == "magnet":
            reduction = float(rng.uniform(0.45, 0.75))
            real_p = p[idx, sl].copy()
            real_q = q[idx, sl].copy()
            p[idx, sl] *= 1.0 - reduction
            q[idx, sl] *= 1.0 - reduction
            hidden_p[sl] += reduction * real_p
            hidden_q[sl] += reduction * real_q
            hidden_kwh = float(reduction * real_p.sum() * 0.5)
            if rng.random() < 0.7:
                events.append(
                    {
                        "consumer_id": case["consumer_id"],
                        "tp_id": tp_id,
                        "timestamp": ts[case["start_idx"] + int(rng.integers(0, 13))],
                        "event_type": "magnet" if rng.random() < 0.6 else "case_open",
                    }
                )
        elif kind == "nabros":
            power = float(rng.uniform(2.5, 8.0))
            hidden_p[sl] += power * (1.0 + rng.normal(0.0, 0.03, size=length))
            hidden_q[sl] += power * HIDDEN_TAN_PHI
            hidden_kwh = float(power * length * 0.5)
            own_dip = float(rng.uniform(5.0, 11.0))
            for phase in _phase_targets(case["phase_line"]):
                u[phase][idx, sl] -= own_dip
            _dip_neighbors(
                rng, u, feeders, phase_lines, case["feeder_id"], case["phase_line"],
                case["start_idx"], case["end_idx"], 5.0, 11.0, idx,
            )
        elif kind == "meter_fault":
            real_p = p[idx, sl].copy()
            real_q = q[idx, sl].copy()
            if rng.random() < 0.5:
                p[idx, sl] = 0.0
                q[idx, sl] = 0.0
            else:
                const_p = float(np.mean(p[idx, max(0, case["start_idx"] - 96) : case["start_idx"]]))
                const_q = float(np.mean(q[idx, max(0, case["start_idx"] - 96) : case["start_idx"]]))
                p[idx, sl] = const_p
                q[idx, sl] = const_q
            hidden_kwh = float(max(0.0, (real_p - p[idx, sl]).sum() * 0.5))
        elif kind == "reactive_violation":
            steps_in_period = np.arange(case["start_idx"], case["end_idx"] + 1)
            work_mask = np.zeros(n_steps, dtype=bool)
            work_mask[steps_in_period] = ((steps_in_period % 48) >= WORK_START_STEP) & (
                (steps_in_period % 48) < WORK_END_STEP
            )
            q[idx, work_mask] = p[idx, work_mask] * case["target_tan_phi"]
            dip = float(rng.uniform(3.0, 8.0))
            feeder_rows = feeders == case["feeder_id"]
            for phase in ("A", "B", "C"):
                phase_mask = (phase_lines == phase) | (phase_lines == "ABC")
                for row_idx in np.where(feeder_rows & phase_mask)[0]:
                    u[phase][row_idx, work_mask] -= dip
        truth.append(
            {
                "consumer_id": case["consumer_id"],
                "tp_id": tp_id,
                "segment": case["segment"],
                "anomaly_type": kind,
                "start_ts": ts[case["start_idx"]],
                "end_ts": ts[case["end_idx"]],
                "is_historical": bool(case["is_historical"]),
                "hidden_kwh": np.float32(hidden_kwh),
                "estimated_damage_rub": (
                    np.float32(0.0)
                    if kind in ("meter_fault", "reactive_violation")
                    else np.float32(hidden_kwh * TARIFF_RUB_PER_KWH)
                ),
            }
        )

    for vacation in vacations:
        if vacation["tp_id"] != tp_id:
            continue
        idx = row_of[vacation["consumer_id"]]
        sl = slice(vacation["start_idx"], vacation["end_idx"] + 1)
        p[idx, sl] = 0.05 * (1.0 + rng.normal(0.0, 0.1, size=sl.stop - sl.start))
        q[idx, sl] = p[idx, sl] * 0.15

    p = np.clip(p, 0.0, None)
    q = np.clip(q, 0.0, None)
    df = pd.DataFrame(
        {
            "consumer_id": pd.Categorical(np.repeat(consumer_ids, n_steps)),
            "timestamp": np.tile(ts, n),
            "p_kw": p.reshape(-1).astype(np.float32),
            "q_kvar": q.reshape(-1).astype(np.float32),
            "u_a": u["A"].reshape(-1).astype(np.float32),
            "u_b": u["B"].reshape(-1).astype(np.float32),
            "u_c": u["C"].reshape(-1).astype(np.float32),
        }
    )

    tp_input = None
    if has_input_meter:
        p_sum = p.sum(axis=0)
        q_sum = q.sum(axis=0)
        loss_frac = rng.uniform(0.03, 0.05, size=n_steps)
        p_input = p_sum + p_sum * loss_frac + hidden_p
        q_input = q_sum * (1.0 + rng.uniform(0.02, 0.04, size=n_steps)) + hidden_q
        tp_input = pd.DataFrame(
            {
                "tp_id": tp_id,
                "timestamp": ts,
                "p_sum_consumers_kw": p_sum.astype(np.float32),
                "p_input_kw": p_input.astype(np.float32),
                "q_input_kvar": q_input.astype(np.float32),
                "imbalance_pct": ((p_input - p_sum) / p_input * 100.0).astype(np.float32),
            }
        )
    return df, tp_input, events, truth


def generate_background_events(
    consumers: pd.DataFrame, rng: np.random.Generator, count: int = 170
) -> list[dict]:
    """Фоновые шумовые события: в основном clock_reset, реже voltage_drop / phase_switch."""
    ts = timestamps()
    events = []
    for _ in range(count):
        row = consumers.iloc[int(rng.integers(0, len(consumers)))]
        roll = rng.random()
        event_type = "clock_reset" if roll < 0.8 else ("voltage_drop" if roll < 0.95 else "phase_switch")
        events.append(
            {
                "consumer_id": row.consumer_id,
                "tp_id": row.tp_id,
                "timestamp": ts[int(rng.integers(0, len(ts)))],
                "event_type": event_type,
            }
        )
    return events


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, compression=PARQUET_COMPRESSION)


def build_processed(raw_dir: Path, out_dir: Path) -> dict:
    """Полный Этап 2: из data/raw в data/processed."""
    substations = pd.read_parquet(raw_dir / "substations.parquet")
    consumers = pd.read_parquet(raw_dir / "consumers.parquet")
    rng = np.random.default_rng(SEED + 300)
    cases = select_anomaly_cases(consumers)
    used = {c["consumer_id"] for c in cases}
    vacations = select_vacations(consumers, used)

    profiles_dir = out_dir / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    tp_inputs, all_events, all_truth = [], [], []
    for tp_index, row in substations.iterrows():
        raw = pd.read_parquet(raw_dir / "profiles" / f"{row.tp_id}.parquet")
        df, tp_input, events, truth = process_tp(
            row.tp_id,
            consumers[consumers["tp_id"] == row.tp_id],
            raw,
            cases,
            vacations,
            bool(row.has_input_meter),
            np.random.default_rng(SEED + 400 + tp_index),
        )
        _write_parquet(df, profiles_dir / f"{row.tp_id}.parquet")
        if tp_input is not None:
            tp_inputs.append(tp_input)
        all_events.extend(events)
        all_truth.extend(truth)

    all_events.extend(generate_background_events(consumers, rng))
    events_df = pd.DataFrame(all_events)
    events_df.insert(0, "event_id", np.arange(1, len(events_df) + 1, dtype=np.int32))
    events_df = events_df[["event_id", "consumer_id", "tp_id", "timestamp", "event_type"]]
    _write_parquet(events_df, out_dir / "events.parquet")

    truth_df = pd.DataFrame(all_truth)
    truth_df.insert(0, "anomaly_id", [f"AN-{i + 1:03d}" for i in range(len(truth_df))])
    truth_df = truth_df[
        [
            "anomaly_id", "consumer_id", "tp_id", "segment", "anomaly_type",
            "start_ts", "end_ts", "is_historical", "hidden_kwh", "estimated_damage_rub",
        ]
    ]
    _write_parquet(truth_df, out_dir / "anomalies_truth.parquet")

    if tp_inputs:
        _write_parquet(pd.concat(tp_inputs, ignore_index=True), out_dir / "tp_inputs.parquet")

    acts_src = truth_df[
        truth_df["is_historical"] & (truth_df["anomaly_type"] != "reactive_violation")
    ].sort_values("start_ts")
    acts = []
    for i, row in enumerate(acts_src.itertuples()):
        act_date = pd.Timestamp(row.end_ts).date() + pd.Timedelta(days=int(rng.integers(1, 6)))
        act_date = min(act_date, pd.Timestamp("2026-10-05").date())
        acts.append(
            {
                "act_id": f"ACT-2026-{i + 1:03d}",
                "consumer_id": row.consumer_id,
                "tp_id": row.tp_id,
                "act_date": act_date,
                "violation_type": row.anomaly_type,
                "recovered_kwh": np.float32(row.hidden_kwh),
                "recovered_rub": (
                    np.float32(0.0)
                    if row.anomaly_type == "meter_fault"
                    else np.float32(row.hidden_kwh * TARIFF_RUB_PER_KWH)
                ),
            }
        )
    _write_parquet(pd.DataFrame(acts), out_dir / "historical_acts.parquet")
    return {"n_cases": len(truth_df), "n_events": len(events_df), "n_acts": len(acts)}
