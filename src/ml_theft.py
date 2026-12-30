"""Обучение LightGBM + Isolation Forest, скоринг хищений и SHAP (Этап 3)."""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

FEATURE_COLUMNS = [
    "phases", "contract_kw", "p_mean", "p_std", "p_p95", "p_min", "load_factor",
    "night_to_day_ratio", "flatline_hours", "zero_share", "p_ratio_to_baseline",
    "p_drop_max_pct", "p_ratio_min_14d", "zero_share_max_14d", "temp_corr",
    "u_min", "u_mean", "u_below_207_share",
    "feeder_phase_u_drop_v", "tp_imbalance_mean_pct", "tp_imbalance_delta_pct",
    "cnt_magnet_case", "cnt_other_events", "utilization_ratio",
]
TARIFF_RUB_PER_KWH = 4.8
RISK_THRESHOLD = 40.0


def _json_value(value):
    """Число -> float, NaN/None -> None, всё остальное (категории) -> str."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return str(value)


def _prepare_features(df: pd.DataFrame) -> pd.DataFrame:
    X = df[FEATURE_COLUMNS].copy()
    X["segment"] = df["segment"].astype("category")
    return X


def train_lightgbm(features_train: pd.DataFrame, labels: pd.Series) -> lgb.LGBMClassifier:
    X = _prepare_features(features_train)
    y = labels.loc[features_train["consumer_id"]].to_numpy(dtype=int)
    model = lgb.LGBMClassifier(
        n_estimators=150,
        max_depth=4,
        min_child_samples=15,
        class_weight="balanced",
        random_state=42,
        verbose=-1,
    )
    model.fit(X, y)
    return model


def iso_scores_by_segment(features_active: pd.DataFrame) -> pd.Series:
    """Isolation Forest внутри каждого сегмента; скор нормализован в [0, 1]."""
    scores = pd.Series(0.0, index=features_active.index, dtype=np.float64)
    numeric = features_active[FEATURE_COLUMNS].fillna(features_active[FEATURE_COLUMNS].median())
    for segment, group in features_active.groupby("segment"):
        model = IsolationForest(n_estimators=100, contamination="auto", random_state=42)
        model.fit(numeric.loc[group.index])
        raw = -model.decision_function(numeric.loc[group.index])
        scores.loc[group.index] = (raw - raw.min()) / (raw.max() - raw.min() + 1e-12)
    return scores


def classify_and_prioritize(row: pd.Series) -> tuple[str, str]:
    """Правила поверх фичей для точек с risk_score >= 40."""
    if row["flatline_hours"] >= 12 or row["zero_share"] >= 0.30:
        if row["cnt_magnet_case"] == 0:
            return "meter_fault", "recalc"
    if (
        row["night_to_day_ratio"] > 0.7
        and row["cnt_magnet_case"] == 0
        and row["p_ratio_to_baseline"] < 0.8
    ):
        return "mining", "urgent_1_2d"
    if row["p_ratio_to_baseline"] < 0.75 or row["cnt_magnet_case"] > 0:
        return "magnet", "planned_3d"
    if (
        row["feeder_phase_u_drop_v"] > 2.5
        and pd.notna(row["tp_imbalance_delta_pct"])
        and row["tp_imbalance_delta_pct"] > 1.0
        and row["p_ratio_to_baseline"] > 0.85
    ):
        return "nabros", "urgent_1_2d"
    return "other_anomaly", "monitor"


def estimate_monthly_loss(row: pd.Series, predicted_type: str) -> float:
    if row["risk_score"] < RISK_THRESHOLD:
        return 0.0
    fraction = {
        "mining": 0.20, "magnet": 0.45, "nabros": 0.08,
        "meter_fault": 0.0, "other_anomaly": 0.10,
    }[predicted_type]
    return float(row["p_mean"] * 720.0 * fraction * TARIFF_RUB_PER_KWH)


def score_active(
    model: lgb.LGBMClassifier, features_active: pd.DataFrame
) -> pd.DataFrame:
    X = _prepare_features(features_active)
    ml_prob = model.predict_proba(X)[:, 1]
    iso_score = iso_scores_by_segment(features_active).to_numpy(dtype=np.float64)
    risk_score = np.round(100.0 * (0.75 * ml_prob + 0.25 * iso_score), 1)
    contrib = model.predict(X, pred_contrib=True)
    feature_names = list(model.feature_name_)
    top_factors = []
    records = features_active.to_dict("records")
    for i, values in enumerate(records):
        ranked = sorted(
            zip(feature_names, contrib[i, :-1]),
            key=lambda pair: abs(pair[1]),
            reverse=True,
        )[:4]
        top_factors.append(
            json.dumps(
                [
                    {
                        "feature": name,
                        "shap": round(float(value), 4),
                        "value": _json_value(values.get(name)),
                    }
                    for name, value in ranked
                ],
                ensure_ascii=False,
            )
        )
    scored = features_active.copy()
    scored["ml_prob"] = ml_prob
    scored["iso_score"] = iso_score
    scored["risk_score"] = risk_score
    scored["top_factors_json"] = top_factors
    predictions = [
        classify_and_prioritize(dict(row)) if risk >= RISK_THRESHOLD else ("normal", "monitor")
        for row, risk in zip(features_active.to_dict("records"), risk_score)
    ]
    scored["predicted_type"] = [p[0] for p in predictions]
    scored["priority"] = [p[1] for p in predictions]
    enriched = scored.to_dict("records")
    scored["estimated_monthly_loss_rub"] = [
        estimate_monthly_loss(row, ptype) for row, ptype in zip(enriched, scored["predicted_type"])
    ]
    return scored[
        [
            "consumer_id", "tp_id", "segment", "ml_prob", "iso_score", "risk_score",
            "predicted_type", "priority", "estimated_monthly_loss_rub", "top_factors_json",
        ]
    ]
