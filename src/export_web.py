"""Сборка витрины для веба: summary.json, чанки профилей, вводы ТП, manifest (Этап 4)."""

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from config import PARQUET_COMPRESSION, SUPPLY_COMPANY, GRID_COMPANY
from explanations import generate_explanation, label_ru

PERIOD_START = "2026-06-01"
PERIOD_END = "2026-11-27"
ACTIVE_START = "2026-10-01"
WEB_WINDOW_START = pd.Timestamp("2026-09-29 00:00:00")
WEB_WINDOW_END = pd.Timestamp("2026-11-27 23:30:00")
TRANSMISSION_TARIFF_RUB_PER_KWH = 1.6
ENERGY_TARIFF_RUB_PER_KWH = 4.8
TOP_EXPLANATIONS = 150


def _clean(value):
    """NaN/Infinity -> None, numpy-скаляры -> Python-типы."""
    if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
        return None
    if isinstance(value, (np.floating,)):
        return _clean(float(value))
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _write_json_compact(data, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _recompute_ukrm(reactive: pd.DataFrame) -> pd.DataFrame:
    """Пересчёт экономии и окупаемости с тарифом передачи 1.6 ₽/кВт·ч."""
    out = reactive.copy()
    surcharge_new = out["surcharge_rub_month"] * (TRANSMISSION_TARIFF_RUB_PER_KWH / ENERGY_TARIFF_RUB_PER_KWH)
    savings = out["ukrm_loss_reduction_kwh_year"] * ENERGY_TARIFF_RUB_PER_KWH + surcharge_new * 12.0
    out["ukrm_savings_rub_year"] = np.where(out["is_violator"], savings, 0.0)
    out["ukrm_payback_months"] = np.where(
        out["is_violator"] & (savings > 0),
        out["ukrm_capex_rub"] / (savings / 12.0),
        0.0,
    )
    return out


def _matrix(raw: pd.DataFrame, column: str, consumer_ids: np.ndarray, n_steps: int) -> np.ndarray:
    ordered = raw.sort_values(["consumer_id", "timestamp"])
    sorted_ids = list(ordered["consumer_id"].unique())
    values = ordered[column].to_numpy(dtype=np.float64).reshape(len(sorted_ids), n_steps)
    position = {cid: i for i, cid in enumerate(sorted_ids)}
    return values[[position[cid] for cid in consumer_ids]]


def export_profile_tp(
    tp_id: str,
    consumers_tp: pd.DataFrame,
    profile: pd.DataFrame,
    weather: pd.DataFrame,
    events: pd.DataFrame,
) -> dict:
    """60 дней почасовых массивов [p, q|null, u] на потребителя; q маскируется у mkd/izhs."""
    window = profile[
        (profile["timestamp"] >= WEB_WINDOW_START) & (profile["timestamp"] <= WEB_WINDOW_END)
    ]
    n_steps = int(window["timestamp"].nunique())
    consumer_ids = consumers_tp["consumer_id"].to_numpy()
    p = _matrix(window, "p_kw", consumer_ids, n_steps)[:, ::2]
    q = _matrix(window, "q_kvar", consumer_ids, n_steps)[:, ::2]
    u_stack = np.stack(
        [_matrix(window, f"u_{phase.lower()}", consumer_ids, n_steps)[:, ::2] for phase in ("A", "B", "C")],
        axis=2,
    )
    u_min = np.nanmin(u_stack, axis=2)
    weather_window = weather[
        (weather["timestamp"] >= WEB_WINDOW_START) & (weather["timestamp"] <= WEB_WINDOW_END)
    ].sort_values("timestamp")
    timestamps = [
        pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M") for t in pd.date_range(WEB_WINDOW_START, periods=n_steps // 2, freq="1h")
    ]
    segment_by_id = dict(zip(consumer_ids, consumers_tp["segment"]))
    events_window = events[
        (events["tp_id"] == tp_id)
        & (events["timestamp"] >= WEB_WINDOW_START)
        & (events["timestamp"] <= WEB_WINDOW_END)
    ]
    events_by_id: dict[str, list] = {}
    for row in events_window.itertuples():
        events_by_id.setdefault(row.consumer_id, []).append(
            {"ts": pd.Timestamp(row.timestamp).strftime("%Y-%m-%dT%H:%M"), "type": row.event_type}
        )
    consumers_out = {}
    for i, cid in enumerate(consumer_ids):
        consumers_out[cid] = {
            "p": [round(float(v), 2) for v in p[i]],
            "q": None
            if segment_by_id[cid] in ("mkd", "izhs")
            else [round(float(v), 2) for v in q[i]],
            "u": [round(float(v), 1) for v in u_min[i]],
            "events": events_by_id.get(cid, []),
        }
    return {
        "tp_id": tp_id,
        "timestamps": timestamps,
        "weather_temp": [round(float(v), 1) for v in weather_window["temp_c"].to_numpy()[::2]],
        "consumers": consumers_out,
    }


def export_tp_inputs(tp_id: str, tp_input: pd.DataFrame) -> dict:
    """Почасовые агрегаты ввода ТП за последние 60 дней."""
    window = tp_input[
        (tp_input["timestamp"] >= WEB_WINDOW_START) & (tp_input["timestamp"] <= WEB_WINDOW_END)
    ].sort_values("timestamp")
    hourly = window.iloc[::2]
    return {
        "tp_id": tp_id,
        "timestamps": [pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M") for t in hourly["timestamp"]],
        "p_input": [round(float(v), 2) for v in hourly["p_input_kw"]],
        "p_sum_consumers": [round(float(v), 2) for v in hourly["p_sum_consumers_kw"]],
        "q_input": [round(float(v), 2) for v in hourly["q_input_kvar"]],
        "imbalance_pct": [round(float(v), 2) for v in hourly["imbalance_pct"]],
    }


def build_web(raw_dir: Path, processed_dir: Path, ml_dir: Path, out_dir: Path) -> dict:
    substations = pd.read_parquet(raw_dir / "substations.parquet")
    consumers = pd.read_parquet(raw_dir / "consumers.parquet")
    weather = pd.read_parquet(raw_dir / "weather.parquet")
    events = pd.read_parquet(processed_dir / "events.parquet")
    truth = pd.read_parquet(processed_dir / "anomalies_truth.parquet")
    acts = pd.read_parquet(processed_dir / "historical_acts.parquet")
    scores = pd.read_parquet(ml_dir / "theft_scores.parquet")
    features_active = pd.read_parquet(ml_dir / "features_active.parquet")
    reactive = _recompute_ukrm(pd.read_parquet(ml_dir / "reactive_analytics.parquet"))
    forecast = pd.read_parquet(ml_dir / "reactive_forecast.parquet")
    with open(ml_dir / "metrics.json", encoding="utf-8") as handle:
        metrics = json.load(handle)

    features_by_id = {row.consumer_id: row._asdict() for row in features_active.itertuples(index=False)}
    active_anomaly_ids = set(
        truth.loc[
            (~truth["is_historical"])
            & truth["anomaly_type"].isin(["mining", "magnet", "meter_fault", "nabros"]),
            "consumer_id",
        ]
    )
    events_active_counts = events[
        (events["timestamp"] >= pd.Timestamp(ACTIVE_START))
        & (events["timestamp"] <= pd.Timestamp(PERIOD_END))
    ].groupby("consumer_id").size().to_dict()
    scores_by_id = {row.consumer_id: row for row in scores.itertuples(index=False)}
    top_ids = set(scores.sort_values("risk_score", ascending=False).head(TOP_EXPLANATIONS)["consumer_id"])
    consumer_by_id = {row.consumer_id: row for row in consumers.itertuples(index=False)}

    consumers_out = []
    for consumer in consumers.itertuples(index=False):
        score = scores_by_id[consumer.consumer_id]
        top_factors = []
        for factor in json.loads(score.top_factors_json):
            top_factors.append(
                {
                    "feature": factor["feature"],
                    "label_ru": label_ru(factor["feature"]),
                    "shap": _clean(factor["shap"]),
                    "value": _clean(factor["value"]),
                }
            )
        explanation = None
        if consumer.consumer_id in top_ids:
            explanation = generate_explanation(
                score.predicted_type,
                float(score.risk_score),
                features_by_id.get(consumer.consumer_id, {}),
                top_factors,
            )
        consumers_out.append(
            {
                "id": consumer.consumer_id,
                "tp_id": consumer.tp_id,
                "feeder_id": int(consumer.feeder_id),
                "segment": consumer.segment,
                "name": consumer.name,
                "address": consumer.address,
                "phases": int(consumer.phases),
                "phase_line": consumer.phase_line,
                "voltage_kv": _clean(float(consumer.voltage_kv)),
                "contract_kw": int(consumer.contract_kw),
                "meter_model": consumer.meter_model,
                "poll_freq_days": int(consumer.poll_freq_days),
                "risk_score": _clean(float(score.risk_score)),
                "ml_prob": _clean(float(score.ml_prob)),
                "iso_score": _clean(float(score.iso_score)),
                "predicted_type": score.predicted_type,
                "priority": score.priority,
                "monthly_loss_rub": _clean(float(score.estimated_monthly_loss_rub)),
                "top_factors": top_factors,
                "explanation": explanation,
                "events_count": int(events_active_counts.get(consumer.consumer_id, 0)),
                "truth_is_anomaly": bool(consumer.consumer_id in active_anomaly_ids),
            }
        )

    tp_inputs_all = pd.read_parquet(processed_dir / "tp_inputs.parquet")
    substations_out = []
    for sub in substations.itertuples(index=False):
        tp_consumers = consumers_out and [c for c in consumers_out if c["tp_id"] == sub.tp_id]
        tp_scores = scores[scores["tp_id"] == sub.tp_id]
        tp_input_window = tp_inputs_all[
            (tp_inputs_all["tp_id"] == sub.tp_id)
            & (tp_inputs_all["timestamp"] >= pd.Timestamp(ACTIVE_START))
        ]
        substations_out.append(
            {
                "tp_id": sub.tp_id,
                "city": sub.city,
                "lat": _clean(float(sub.lat)),
                "lon": _clean(float(sub.lon)),
                "voltage_kv": _clean(float(sub.voltage_kv)),
                "nominal_power_kva": int(sub.nominal_power_kva),
                "has_input_meter": bool(sub.has_input_meter),
                "consumers_count": len(tp_consumers),
                "high_risk_count": int((tp_scores["risk_score"] >= 70).sum()),
                "avg_imbalance_pct": (
                    _clean(float(tp_input_window["imbalance_pct"].mean()))
                    if sub.has_input_meter and len(tp_input_window)
                    else None
                ),
                "reactive_violators_count": int(
                    reactive.loc[
                        (reactive["tp_id"] == sub.tp_id) & reactive["is_violator"], "consumer_id"
                    ].nunique()
                ),
                "voltage_below_gost_count": int(
                    features_active[
                        (features_active["tp_id"] == sub.tp_id)
                        & (features_active["u_below_207_share"] > 0)
                    ].shape[0]
                ),
            }
        )

    violators = reactive[reactive["is_violator"]]
    summary = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "period_start": PERIOD_START,
            "period_end": PERIOD_END,
            "active_start": ACTIVE_START,
        },
        "company_sales": SUPPLY_COMPANY,
        "company_grid": GRID_COMPANY,
        "kpis": {
            "total_consumers": int(len(consumers)),
            "total_substations": int(len(substations)),
            "high_risk_count": int((scores["risk_score"] >= 70).sum()),
            "medium_risk_count": int(((scores["risk_score"] >= 40) & (scores["risk_score"] < 70)).sum()),
            "estimated_monthly_loss_rub": _clean(float(scores.loc[scores["risk_score"] >= 70, "estimated_monthly_loss_rub"].sum())),
            "ml_precision_at_50": _clean(metrics["precision_at_50"]),
            "ml_recall_at_70": _clean(metrics["recall_at_70"]),
            "ml_lift_at_50": _clean(metrics["lift_at_50"]),
            "ml_roc_auc": _clean(metrics["roc_auc"]),
            "reactive_violators_count": int(len(violators)),
            "ukrm_total_kvar": int(violators["ukrm_recommended_kvar"].sum()),
            "ukrm_total_capex_rub": _clean(float(violators["ukrm_capex_rub"].sum())),
            "ukrm_total_savings_rub_year": _clean(float(violators["ukrm_savings_rub_year"].sum())),
            "ukrm_avg_payback_months": _clean(float(violators["ukrm_payback_months"].mean())),
        },
        "substations": substations_out,
        "consumers": consumers_out,
        "reactive": [
            {
                "id": row.consumer_id,
                "tp_id": row.tp_id,
                "name": consumer_by_id[row.consumer_id].name,
                "address": consumer_by_id[row.consumer_id].address,
                "segment": row.segment,
                "voltage_kv": _clean(float(row.voltage_kv)),
                "tan_phi_limit": _clean(float(row.tan_phi_limit)),
                "tan_phi_fact": _clean(float(row.tan_phi_fact_work)),
                "tan_phi_p95": _clean(float(row.tan_phi_p95)),
                "is_violator": bool(row.is_violator),
                "voltage_below_gost_hours": _clean(float(row.voltage_below_gost_hours)),
                "ukrm_kvar": int(row.ukrm_recommended_kvar),
                "ukrm_capex_rub": _clean(float(row.ukrm_capex_rub)),
                "freed_kva": _clean(float(row.freed_capacity_kva)),
                "savings_rub_year": _clean(float(row.ukrm_savings_rub_year)),
                "payback_months": _clean(float(row.ukrm_payback_months)),
            }
            for row in reactive.itertuples(index=False)
        ],
        "reactive_forecast": [
            {
                "tp_id": row.tp_id,
                "timestamp": pd.Timestamp(row.timestamp).strftime("%Y-%m-%dT%H:%M"),
                "q_actual_kvar": _clean(float(row.q_actual_kvar)),
                "q_forecast_kvar": _clean(float(row.q_forecast_kvar)),
                "p_actual_kw": _clean(float(row.p_actual_kw)),
                "tan_phi_forecast": _clean(float(row.tan_phi_forecast)),
                "ukrm_step_recommended_kvar": int(row.ukrm_step_recommended_kvar),
            }
            for row in forecast.itertuples(index=False)
        ],
        "historical_acts": [
            {
                "act_id": row.act_id,
                "consumer_id": row.consumer_id,
                "tp_id": row.tp_id,
                "act_date": str(row.act_date),
                "violation_type": row.violation_type,
                "recovered_kwh": _clean(float(row.recovered_kwh)),
                "recovered_rub": _clean(float(row.recovered_rub)),
            }
            for row in acts.itertuples(index=False)
        ],
        "metrics": metrics,
    }
    _write_json_compact(summary, out_dir / "summary.json")

    profiles_dir = out_dir / "profiles"
    tp_inputs_dir = out_dir / "tp_inputs"
    manifest_profiles = {}
    manifest_inputs = {}
    for sub in substations.itertuples(index=False):
        relative = f"profiles/{sub.tp_id}.json"
        _write_json_compact(
            export_profile_tp(
                sub.tp_id,
                consumers[consumers["tp_id"] == sub.tp_id],
                pd.read_parquet(processed_dir / "profiles" / f"{sub.tp_id}.parquet"),
                weather,
                events,
            ),
            out_dir / relative,
        )
        manifest_profiles[sub.tp_id] = relative
        if sub.has_input_meter:
            relative_in = f"tp_inputs/{sub.tp_id}.json"
            _write_json_compact(
                export_tp_inputs(sub.tp_id, tp_inputs_all[tp_inputs_all["tp_id"] == sub.tp_id]),
                out_dir / relative_in,
            )
            manifest_inputs[sub.tp_id] = relative_in
    manifest = {
        "generated_at": summary["meta"]["generated_at"],
        "summary": "summary.json",
        "profiles": manifest_profiles,
        "tp_inputs": manifest_inputs,
        "counts": {
            "substations": len(substations),
            "consumers": len(consumers),
            "reactive": len(reactive),
            "reactive_forecast": len(forecast),
            "historical_acts": len(acts),
        },
    }
    _write_json_compact(manifest, out_dir / "manifest.json")
    return summary
