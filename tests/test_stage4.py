import json
from pathlib import Path

import pandas as pd
import pytest

from export_web import build_web

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
ML_DIR = PROJECT_ROOT / "data" / "ml"


@pytest.fixture(scope="module")
def web_dir(tmp_path_factory):
    if not (ML_DIR / "theft_scores.parquet").exists():
        pytest.skip("data/ml не сгенерирован — сначала run Этапа 3")
    out_dir = tmp_path_factory.mktemp("web") / "data"
    build_web(RAW_DIR, PROCESSED_DIR, ML_DIR, out_dir)
    return out_dir


def _reject_constant(value):
    raise ValueError(f"Недопустимая константа в JSON: {value}")


def _load_summary(web_dir: Path) -> dict:
    with open(web_dir / "summary.json", encoding="utf-8") as handle:
        return json.load(handle, parse_constant=_reject_constant)


def test_web_files_exist_and_budget(web_dir):
    assert (web_dir / "manifest.json").exists()
    assert (web_dir / "summary.json").exists()
    profile_files = sorted((web_dir / "profiles").glob("*.json")) + sorted((web_dir / "profiles").glob("*.json.gz"))
    assert len(profile_files) == 20
    input_files = sorted((web_dir / "tp_inputs").glob("*.json"))
    assert len(input_files) == 16
    assert (web_dir / "summary.json").stat().st_size <= 3.0 * 1024 * 1024
    total = sum(p.stat().st_size for p in web_dir.rglob("*") if p.is_file())
    assert total <= 65.0 * 1024 * 1024, total / 1024 / 1024
    assert all(p.stat().st_size <= 10.0 * 1024 * 1024 for p in web_dir.rglob("*") if p.is_file())


def test_summary_schema_and_counts(web_dir):
    summary = _load_summary(web_dir)
    assert len(summary["substations"]) == 20
    assert len(summary["consumers"]) == 2500
    assert len(summary["reactive"]) == 400
    assert len(summary["reactive_forecast"]) == 240
    assert len(summary["historical_acts"]) == 350
    assert summary["company_sales"] == "ЧубайсЭнергосбыт"
    assert summary["company_grid"] == "РегионСети"


def test_explanations_and_shap_labels(web_dir):
    summary = _load_summary(web_dir)
    top = sorted(summary["consumers"], key=lambda c: c["risk_score"], reverse=True)[:150]
    for consumer in top:
        assert isinstance(consumer["explanation"], str) and len(consumer["explanation"]) >= 40
    assert all(factor.get("label_ru") for c in summary["consumers"] for factor in c["top_factors"])


def test_reactive_masking_and_payback(web_dir):
    consumers = pd.read_parquet(RAW_DIR / "consumers.parquet")
    segment_by_id = dict(zip(consumers["consumer_id"], consumers["segment"]))
    profile = json.loads((web_dir / "profiles" / "TP-005.json").read_text(encoding="utf-8"))
    assert len(profile["timestamps"]) == 1440
    for consumer_id, data in profile["consumers"].items():
        assert len(data["p"]) == 1440 and len(data["u"]) == 1440
        if segment_by_id[consumer_id] in ("mkd", "izhs"):
            assert data["q"] is None
        else:
            assert isinstance(data["q"], list) and len(data["q"]) == 1440
    summary = _load_summary(web_dir)
    assert 8.0 <= summary["kpis"]["ukrm_avg_payback_months"] <= 36.0


def test_no_real_company_names(web_dir):
    text = (web_dir / "summary.json").read_text(encoding="utf-8")
    assert "ЧЭСК" not in text and "Чувашэнерго" not in text
