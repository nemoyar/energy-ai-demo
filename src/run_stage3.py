"""CLI Этапа 3: ML-скоринг, SHAP, аналитика реактива, прогноз и метрики."""

import json
import resource
import time
from pathlib import Path

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from features import build_features, write_parquet as write_features_parquet
from ml_reactive import reactive_analytics, reactive_forecast, write_parquet as write_ml_parquet
from ml_theft import score_active, train_lightgbm

TRAIN_START = pd.Timestamp("2026-06-15 00:00:00")
TRAIN_END = pd.Timestamp("2026-09-30 23:30:00")
ACTIVE_START = pd.Timestamp("2026-10-01 00:00:00")
ACTIVE_END = pd.Timestamp("2026-11-27 23:30:00")


def compute_metrics(
    scores: pd.DataFrame, truth: pd.DataFrame, reactive: pd.DataFrame, forecast: pd.DataFrame
) -> dict:
    """Честные метрики: anomalies_truth читается только здесь."""
    active_theft = truth[
        (~truth["is_historical"])
        & truth["anomaly_type"].isin(["mining", "magnet", "meter_fault", "nabros"])
    ]
    y_true = scores["consumer_id"].isin(set(active_theft["consumer_id"])).to_numpy(dtype=int)
    ranked = scores.sort_values("risk_score", ascending=False)
    type_by_id = dict(zip(active_theft["consumer_id"], active_theft["anomaly_type"]))
    metrics: dict = {
        "roc_auc": float(roc_auc_score(y_true, scores["ml_prob"])),
        "pr_auc": float(average_precision_score(y_true, scores["ml_prob"])),
        "precision_at_50": float(ranked.head(50)["consumer_id"].isin(set(active_theft["consumer_id"])).mean()),
        "recall_at_50": float(
            ranked.head(50)["consumer_id"].isin(set(active_theft["consumer_id"])).sum() / len(active_theft)
        ),
        "recall_at_70": float(
            ranked.head(70)["consumer_id"].isin(set(active_theft["consumer_id"])).sum() / len(active_theft)
        ),
        "false_alarm_rate_at_50": float(
            1.0 - ranked.head(50)["consumer_id"].isin(set(active_theft["consumer_id"])).mean()
        ),
        "lift_at_50": float(
            ranked.head(50)["consumer_id"].isin(set(active_theft["consumer_id"])).mean() / (len(active_theft) / len(scores))
        ),
        "recall_by_type": {
            kind: float(
                ranked.head(70)["consumer_id"].isin(
                    set(active_theft.loc[active_theft["anomaly_type"] == kind, "consumer_id"])
                ).sum()
                / max(1, int((active_theft["anomaly_type"] == kind).sum()))
            )
            for kind in ("mining", "magnet", "meter_fault", "nabros")
        },
        "reactive_violators_detected": int(
            reactive.loc[reactive["is_violator"], "consumer_id"].isin(
                set(truth.loc[truth["anomaly_type"] == "reactive_violation", "consumer_id"])
            ).sum()
        ),
        "reactive_forecast_mae_kvar": float(
            (forecast["q_forecast_kvar"] - forecast["q_actual_kvar"]).abs().mean()
        ),
        "reactive_forecast_mape_pct": float(
            ((forecast["q_forecast_kvar"] - forecast["q_actual_kvar"]).abs() / forecast["q_actual_kvar"]).mean() * 100.0
        ),
    }
    return metrics


def build_ml(raw_dir: Path, processed_dir: Path, out_dir: Path) -> dict:
    features_train = build_features(raw_dir, processed_dir, TRAIN_START, TRAIN_END)
    features_active = build_features(raw_dir, processed_dir, ACTIVE_START, ACTIVE_END)
    acts = pd.read_parquet(processed_dir / "historical_acts.parquet")
    labels = pd.Series(0, index=features_train["consumer_id"], dtype=int)
    labels.loc[labels.index.isin(set(acts["consumer_id"]))] = 1
    model = train_lightgbm(features_train, labels)
    scores = score_active(model, features_active)
    reactive = reactive_analytics(raw_dir, processed_dir)
    forecast = reactive_forecast(raw_dir, processed_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_features_parquet(features_active, out_dir / "features_active.parquet")
    write_ml_parquet(scores, out_dir / "theft_scores.parquet")
    write_ml_parquet(reactive, out_dir / "reactive_analytics.parquet")
    write_ml_parquet(forecast, out_dir / "reactive_forecast.parquet")
    truth = pd.read_parquet(processed_dir / "anomalies_truth.parquet")
    metrics = compute_metrics(scores, truth, reactive, forecast)
    with open(out_dir / "metrics.json", "w", encoding="utf-8") as handle:
        json.dump(metrics, handle, ensure_ascii=False, indent=2)
    return metrics


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    started = time.perf_counter()
    metrics = build_ml(root / "data" / "raw", root / "data" / "processed", root / "data" / "ml")
    print(
        f"elapsed: {time.perf_counter() - started:.1f}s, "
        f"peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB"
    )
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
