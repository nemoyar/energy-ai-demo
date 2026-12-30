"""Аналитика реактивной энергии, расчёт УКРМ и 24-часовой прогноз Q (Этап 3)."""

from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from config import PARQUET_COMPRESSION

UKRM_STEPS_KVAR = (10, 25, 50, 100, 150, 200, 300)
TARIFF_RUB_PER_KWH = 4.8
BASE_TECH_LOSS_SHARE = 0.05
WORK_STEPS = np.arange(16, 40)


def _round_up_to_step(value: float) -> int:
    for step in UKRM_STEPS_KVAR:
        if value <= step:
            return step
    return UKRM_STEPS_KVAR[-1]


def reactive_analytics(
    raw_dir: Path, processed_dir: Path, window_days: int = 30
) -> pd.DataFrame:
    """Нарушения tan_phi и эффект УКРМ для msb/prom за последние 30 дней активного окна."""
    consumers = pd.read_parquet(raw_dir / "consumers.parquet")
    target = consumers[consumers["segment"].isin(["msb", "prom"])]
    end_ts = pd.Timestamp("2026-11-27 23:30:00")
    start_ts = end_ts - pd.Timedelta(minutes=30 * (window_days * 48 - 1))
    rows = []
    for tp_id, group in target.groupby("tp_id"):
        profile = pd.read_parquet(processed_dir / "profiles" / f"{tp_id}.parquet")
        window = profile[
            (profile["timestamp"] >= start_ts) & (profile["timestamp"] <= end_ts)
        ]
        for consumer in group.itertuples():
            sub = window[window["consumer_id"] == consumer.consumer_id]
            steps = sub["timestamp"].to_numpy()
            step_of_day = (pd.to_datetime(sub["timestamp"]).dt.hour * 2 + pd.to_datetime(sub["timestamp"]).dt.minute // 30).to_numpy()
            work = np.isin(step_of_day, WORK_STEPS)
            p_work = sub.loc[work, "p_kw"].to_numpy(dtype=np.float64)
            q_work = sub.loc[work, "q_kvar"].to_numpy(dtype=np.float64)
            tan_series = q_work / np.where(p_work > 0, p_work, np.nan)
            p_mean = float(np.mean(p_work))
            q_mean = float(np.mean(q_work))
            tan_fact = float(q_mean / p_mean) if p_mean > 0 else 0.0
            u_min_per_step = np.nanmin(
                sub[["u_a", "u_b", "u_c"]].to_numpy(dtype=np.float64), axis=1
            )
            below_hours = float(np.sum(u_min_per_step < 207.0) * 0.5)
            p_p95 = float(np.percentile(sub["p_kw"], 95))
            is_violator = bool(tan_fact > consumer.tan_phi_limit)
            recommended = 0
            capex = freed = loss_reduction = surcharge_month = savings_year = payback = 0.0
            if is_violator:
                recommended = _round_up_to_step(p_p95 * (tan_fact - consumer.tan_phi_limit))
                capex = recommended * (3500.0 if consumer.voltage_kv < 1.0 else 5500.0) + 45000.0
                freed = p_p95 * (
                    np.sqrt(1.0 + tan_fact**2) - np.sqrt(1.0 + consumer.tan_phi_limit**2)
                )
                annual_energy = float(np.mean(sub["p_kw"])) * 24.0 * 365.0
                before_share = tan_fact**2 / (1.0 + tan_fact**2)
                after_share = consumer.tan_phi_limit**2 / (1.0 + consumer.tan_phi_limit**2)
                loss_reduction = annual_energy * BASE_TECH_LOSS_SHARE * (before_share - after_share)
                surcharge_month = (
                    float(np.mean(sub["p_kw"])) * 720.0 * TARIFF_RUB_PER_KWH
                    * (tan_fact - consumer.tan_phi_limit) * 2.0
                )
                savings_year = loss_reduction * TARIFF_RUB_PER_KWH + surcharge_month * 12.0
                payback = capex / (savings_year / 12.0) if savings_year > 0 else 0.0
            rows.append(
                {
                    "consumer_id": consumer.consumer_id,
                    "tp_id": tp_id,
                    "segment": consumer.segment,
                    "voltage_kv": consumer.voltage_kv,
                    "tan_phi_limit": consumer.tan_phi_limit,
                    "p_mean_work_kw": np.float32(p_mean),
                    "q_mean_work_kvar": np.float32(q_mean),
                    "tan_phi_fact_work": np.float32(tan_fact),
                    "tan_phi_p95": np.float32(np.nanpercentile(tan_series, 95)),
                    "is_violator": is_violator,
                    "voltage_below_gost_hours": np.float32(below_hours),
                    "ukrm_recommended_kvar": int(recommended),
                    "ukrm_capex_rub": np.float32(capex),
                    "freed_capacity_kva": np.float32(freed),
                    "ukrm_loss_reduction_kwh_year": np.float32(loss_reduction),
                    "surcharge_rub_month": np.float32(surcharge_month),
                    "ukrm_savings_rub_year": np.float32(savings_year),
                    "ukrm_payback_months": np.float32(payback),
                }
            )
    return pd.DataFrame(rows)


def select_forecast_tps(raw_dir: Path, processed_dir: Path) -> list[str]:
    """2 пром-ТП 10 кВ с has_input_meter + 3 ТП 0,4 кВ с наибольшим q_input_kvar."""
    substations = pd.read_parquet(raw_dir / "substations.parquet")
    tp_inputs = pd.read_parquet(processed_dir / "tp_inputs.parquet")
    prom_tps = substations[
        (substations["voltage_kv"] == 10.0) & substations["has_input_meter"]
    ]["tp_id"].tolist()[:2]
    q_mean = tp_inputs.groupby("tp_id")["q_input_kvar"].mean()
    low_voltage = [
        tp for tp in q_mean.sort_values(ascending=False).index
        if float(substations.loc[substations["tp_id"] == tp, "voltage_kv"].iloc[0]) < 1.0
    ][:3]
    return prom_tps + low_voltage


def _forecast_frame(tp_data: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    merged = tp_data.merge(weather[["timestamp", "temp_c"]], on="timestamp", how="left")
    merged = merged.sort_values("timestamp").reset_index(drop=True)
    q = merged["q_input_kvar"].to_numpy(dtype=np.float64)
    frame = pd.DataFrame(
        {
            "timestamp": merged["timestamp"],
            "q_input_kvar": q,
            "p_input_kw": merged["p_input_kw"].to_numpy(dtype=np.float64),
            "temp_c": merged["temp_c"].to_numpy(dtype=np.float64),
            "hour": merged["timestamp"].dt.hour.to_numpy(),
            "dow": merged["timestamp"].dt.day_of_week.to_numpy(),
        }
    )
    frame["q_lag_24h"] = np.concatenate((np.full(48, np.nan), q[:-48]))
    frame["q_lag_48h"] = np.concatenate((np.full(96, np.nan), q[:-96]))
    frame["q_lag_168h"] = np.concatenate((np.full(336, np.nan), q[:-336]))
    return frame


def reactive_forecast(raw_dir: Path, processed_dir: Path) -> pd.DataFrame:
    """Прогноз q_input_kvar на 2026-11-27 (48 точек на ТП) по одной ТП за раз."""
    weather = pd.read_parquet(raw_dir / "weather.parquet")
    tp_inputs = pd.read_parquet(processed_dir / "tp_inputs.parquet")
    substations = pd.read_parquet(raw_dir / "substations.parquet")
    voltage_by_tp = dict(zip(substations["tp_id"], substations["voltage_kv"]))
    forecast_start = pd.Timestamp("2026-11-27 00:00:00")
    forecast_end = pd.Timestamp("2026-11-27 23:30:00")
    rows = []
    for tp_id in select_forecast_tps(raw_dir, processed_dir):
        frame = _forecast_frame(tp_inputs[tp_inputs["tp_id"] == tp_id], weather)
        train = frame[frame["timestamp"] < forecast_start].dropna()
        target = frame[(frame["timestamp"] >= forecast_start) & (frame["timestamp"] <= forecast_end)]
        feature_cols = ["q_lag_24h", "q_lag_48h", "q_lag_168h", "hour", "dow", "temp_c"]
        model = lgb.LGBMRegressor(
            n_estimators=200, max_depth=4, min_child_samples=15, random_state=42, verbose=-1
        )
        model.fit(train[feature_cols], train["q_input_kvar"])
        forecast = model.predict(target[feature_cols])
        limit = 0.4 if float(voltage_by_tp[tp_id]) >= 1.0 else 0.35
        for row, predicted_q in zip(target.itertuples(), forecast):
            tan_fc = float(predicted_q / row.p_input_kw) if row.p_input_kw > 0 else 0.0
            needed = row.p_input_kw * (tan_fc - limit) if tan_fc > limit else 0.0
            rows.append(
                {
                    "tp_id": tp_id,
                    "timestamp": row.timestamp,
                    "q_actual_kvar": np.float32(row.q_input_kvar),
                    "q_forecast_kvar": np.float32(predicted_q),
                    "p_actual_kw": np.float32(row.p_input_kw),
                    "tan_phi_forecast": np.float32(tan_fc),
                    "ukrm_step_recommended_kvar": int(_round_up_to_step(needed)) if needed > 0 else 0,
                }
            )
    return pd.DataFrame(rows)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, compression=PARQUET_COMPRESSION)
