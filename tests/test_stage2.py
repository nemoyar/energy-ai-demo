from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from anomalies import build_processed

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"


@pytest.fixture(scope="module")
def processed(tmp_path_factory):
    if not (RAW_DIR / "profiles" / "TP-001.parquet").exists():
        pytest.skip("data/raw не сгенерирован — сначала run Этапа 1")
    out_dir = tmp_path_factory.mktemp("processed")
    build_processed(RAW_DIR, out_dir)
    return out_dir


def _truth(processed: Path) -> pd.DataFrame:
    return pd.read_parquet(processed / "anomalies_truth.parquet")


def test_anomalies_counts_and_split(processed):
    truth = _truth(processed)
    assert len(truth) == 460
    assert truth["anomaly_type"].value_counts().to_dict() == {
        "mining": 71, "magnet": 139, "nabros": 71, "meter_fault": 119,
        "reactive_violation": 60,
    }
    process1 = truth[truth["anomaly_type"] != "reactive_violation"]
    assert int(process1["is_historical"].sum()) == 350
    assert int((~process1["is_historical"]).sum()) == 50
    assert truth["consumer_id"].is_unique


def test_historical_acts_integrity(processed):
    acts = pd.read_parquet(processed / "historical_acts.parquet")
    assert len(acts) == 350
    assert (acts["violation_type"] != "reactive_violation").all()
    assert acts["act_date"].le(pd.Timestamp("2026-10-05").date()).all()
    non_fault = acts[acts["violation_type"] != "meter_fault"]
    assert (non_fault["recovered_rub"] > 0).all()
    assert (non_fault["recovered_kwh"] > 0).all()
    assert acts["act_id"].tolist() == [f"ACT-2026-{i:03d}" for i in range(1, 351)]


def test_physics_after_injection(processed):
    substations = pd.read_parquet(RAW_DIR / "substations.parquet")
    tp_10kv = substations.loc[substations["voltage_kv"] == 10.0, "tp_id"].iloc[0]
    tp_04 = substations.loc[substations["voltage_kv"] == 0.4, "tp_id"].iloc[0]
    tp_04_second = substations.loc[substations["voltage_kv"] == 0.4, "tp_id"].iloc[1]
    consumers = pd.read_parquet(RAW_DIR / "consumers.parquet")
    for tp_id in (tp_10kv, tp_04, tp_04_second):
        df = pd.read_parquet(processed / "profiles" / f"{tp_id}.parquet")
        assert df["p_kw"].ge(0).all() and df["q_kvar"].ge(0).all()
        assert not df["p_kw"].isna().any() and not df["q_kvar"].isna().any()
        for col in ("u_a", "u_b", "u_c"):
            assert df[col].dropna().between(180.0, 260.0).all()
        expected_rows = int((consumers["tp_id"] == tp_id).sum()) * 8640
        assert len(df) == expected_rows


def test_tp_imbalance_signal(processed):
    tp_inputs = pd.read_parquet(processed / "tp_inputs.parquet")
    assert len(tp_inputs) == 16 * 8640
    truth = _truth(processed)
    hidden_active = truth[
        (~truth["is_historical"]) & truth["anomaly_type"].isin(["magnet", "nabros"])
    ]
    worst_tp = hidden_active.groupby("tp_id")["hidden_kwh"].sum().idxmax()
    intervals = hidden_active[hidden_active["tp_id"] == worst_tp]
    tp_rows = tp_inputs[tp_inputs["tp_id"] == worst_tp]
    during = pd.Series(False, index=tp_rows.index)
    for case in intervals.itertuples():
        during |= (tp_rows["timestamp"] >= case.start_ts) & (tp_rows["timestamp"] <= case.end_ts)
    mean_imbalance = tp_rows.loc[during, "imbalance_pct"].mean()
    assert mean_imbalance > 5.5, mean_imbalance


def test_reactive_violation_signal(processed):
    truth = _truth(processed)
    reactive = truth[truth["anomaly_type"] == "reactive_violation"]
    consumers = pd.read_parquet(RAW_DIR / "consumers.parquet")
    limit_by_id = dict(zip(consumers["consumer_id"], consumers["tan_phi_limit"]))
    for row in reactive.itertuples():
        df = pd.read_parquet(processed / "profiles" / f"{row.tp_id}.parquet")
        sub = df[df["consumer_id"] == row.consumer_id]
        mask = (sub["timestamp"] >= row.start_ts) & (sub["timestamp"] <= row.end_ts)
        mask &= (sub["timestamp"].dt.hour * 2 + sub["timestamp"].dt.minute // 30).between(16, 39)
        tan_phi = (sub.loc[mask, "q_kvar"] / sub.loc[mask, "p_kw"].replace(0, np.nan)).mean()
        assert tan_phi > limit_by_id[row.consumer_id], (row.consumer_id, tan_phi)


def test_events_and_no_leakage(processed):
    events = pd.read_parquet(processed / "events.parquet")
    assert set(events["event_type"]).issuperset({"magnet", "case_open", "clock_reset"})
    truth = _truth(processed)
    magnet_cases = truth[truth["anomaly_type"] == "magnet"]
    flagged = events[events["event_type"].isin(["magnet", "case_open"])]
    without_event = 0
    for case in magnet_cases.itertuples():
        nearby = flagged[
            (flagged["consumer_id"] == case.consumer_id)
            & (flagged["timestamp"] >= case.start_ts - pd.Timedelta(days=1))
            & (flagged["timestamp"] <= case.start_ts + pd.Timedelta(days=1))
        ]
        if nearby.empty:
            without_event += 1
    assert without_event / len(magnet_cases) > 0.20
