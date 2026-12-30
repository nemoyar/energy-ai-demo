import json
from pathlib import Path

import pandas as pd
import pytest

from run_stage3 import build_ml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


@pytest.fixture(scope="module")
def ml_dir(tmp_path_factory):
    if not (PROCESSED_DIR / "profiles" / "TP-001.parquet").exists():
        pytest.skip("data/processed не сгенерирован — сначала run Этапа 2")
    out_dir = tmp_path_factory.mktemp("ml")
    build_ml(RAW_DIR, PROCESSED_DIR, out_dir)
    return out_dir


@pytest.fixture(scope="module")
def metrics(ml_dir):
    with open(ml_dir / "metrics.json", encoding="utf-8") as handle:
        return json.load(handle)


def test_outputs_exist_and_shapes(ml_dir):
    for name in (
        "features_active.parquet", "theft_scores.parquet", "reactive_analytics.parquet",
        "reactive_forecast.parquet", "metrics.json",
    ):
        assert (ml_dir / name).exists(), name
    scores = pd.read_parquet(ml_dir / "theft_scores.parquet")
    assert len(scores) == 2500
    assert not scores[["risk_score", "ml_prob", "iso_score"]].isna().any().any()
    assert len(pd.read_parquet(ml_dir / "reactive_analytics.parquet")) == 400
    assert len(pd.read_parquet(ml_dir / "reactive_forecast.parquet")) == 240


def test_score_ranges_and_shap(ml_dir):
    scores = pd.read_parquet(ml_dir / "theft_scores.parquet")
    assert scores["risk_score"].between(0, 100).all()
    for raw in scores["top_factors_json"]:
        factors = json.loads(raw)
        assert len(factors) == 4
        assert all(set(factor) == {"feature", "shap", "value"} for factor in factors)


def test_ml_quality_thresholds(metrics):
    assert metrics["roc_auc"] >= 0.88, metrics
    assert metrics["precision_at_50"] >= 0.55, metrics
    assert metrics["recall_at_70"] >= 0.60, metrics
    assert metrics["lift_at_50"] >= 25.0, metrics


def test_reactive_detection_and_ukrm(ml_dir, metrics):
    assert metrics["reactive_violators_detected"] >= 55, metrics
    reactive = pd.read_parquet(ml_dir / "reactive_analytics.parquet")
    violators = reactive[reactive["is_violator"]]
    assert (violators["ukrm_recommended_kvar"] > 0).all()
    assert (violators["freed_capacity_kva"] > 0).all()
    assert (violators["ukrm_payback_months"] > 0).all()


def test_reactive_forecast_accuracy(metrics):
    assert metrics["reactive_forecast_mape_pct"] <= 15.0, metrics


def test_no_leakage_in_features(ml_dir):
    columns = set(pd.read_parquet(ml_dir / "features_active.parquet").columns)
    forbidden = {"anomaly_type", "is_historical", "hidden_kwh", "estimated_damage_rub"}
    assert not (columns & forbidden)
