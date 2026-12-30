import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from config import N_STEPS, SEED, STORAGE_BUDGET_MB
from profiles import generate_all_profiles, generate_tp_profiles
from topology import generate_consumers, generate_substations, generate_weather


def test_topology_counts():
    substations = generate_substations()
    consumers = generate_consumers(substations)
    assert len(substations) == 20
    assert len(consumers) == 2500
    assert (substations["tp_id"] == [f"TP-{i:03d}" for i in range(1, 21)]).all()
    assert consumers["segment"].value_counts().to_dict() == {
        "mkd": 1500, "izhs": 600, "msb": 350, "prom": 50,
    }
    assert set(consumers["tp_id"]).issubset(set(substations["tp_id"]))
    assert (consumers.loc[consumers["segment"] == "prom", "voltage_kv"] == 10.0).all()
    assert int((substations["voltage_kv"] == np.float32(0.4)).sum()) == 16
    assert int((substations["voltage_kv"] == np.float32(10.0)).sum()) == 4


def test_weather_integrity():
    weather = generate_weather()
    assert len(weather) == N_STEPS == 8640
    assert not weather.isna().any().any()
    assert weather["temp_c"].between(-25, 40).all()
    assert weather["timestamp"].iloc[0] == pd.Timestamp("2026-06-01 00:00:00")
    assert weather["timestamp"].iloc[-1] == pd.Timestamp("2026-11-27 23:30:00")


@pytest.fixture(scope="module")
def topology():
    substations = generate_substations()
    return substations, generate_consumers(substations), generate_weather()


def _profile_files(topology, tmp_path: Path, count: int = 3):
    substations, consumers, weather = topology
    tp_10kv = substations.loc[substations["voltage_kv"] == 10.0, "tp_id"].iloc[0]
    tp_04 = substations.loc[substations["voltage_kv"] == 0.4, "tp_id"].iloc[0]
    tp_04_second = substations.loc[substations["voltage_kv"] == 0.4, "tp_id"].iloc[1]
    chosen = [tp_10kv, tp_04, tp_04_second][:count]
    frames = {}
    for tp_index, tp_id in enumerate(chosen):
        df = generate_tp_profiles(consumers[consumers["tp_id"] == tp_id], weather, tp_index)
        path = tmp_path / f"{tp_id}.parquet"
        df.to_parquet(path, index=False, compression="zstd")
        frames[tp_id] = (df, path)
    return frames


def test_profiles_schema_and_physics(topology, tmp_path):
    frames = _profile_files(topology, tmp_path)
    assert len(frames) == 3
    _, consumers, _ = topology
    for tp_id, (df, _path) in frames.items():
        n_consumers = int((consumers["tp_id"] == tp_id).sum())
        assert len(df) == n_consumers * N_STEPS
        assert df["p_kw"].ge(0).all() and df["q_kvar"].ge(0).all()
        assert not df["p_kw"].isna().any() and not df["q_kvar"].isna().any()
        for col in ("u_a", "u_b", "u_c"):
            assert df[col].dropna().between(205.0, 250.0).all()
        per_consumer = df.groupby("consumer_id")[["u_a", "u_b", "u_c"]].count()
        tp_consumers = consumers[consumers["tp_id"] == tp_id]
        for consumer_id, row in per_consumer.iterrows():
            phase_line = tp_consumers.loc[tp_consumers["consumer_id"] == consumer_id, "phase_line"].iloc[0]
            expected = 3 if phase_line == "ABC" else 1
            assert int(row.sum() / N_STEPS) == expected


def test_reproducibility():
    first_sub = generate_substations()
    first_cons = generate_consumers(first_sub)
    first_weather = generate_weather()
    assert SEED == 42
    assert_frame_equal(first_sub, generate_substations())
    assert_frame_equal(first_cons, generate_consumers(first_sub))
    assert_frame_equal(first_weather, generate_weather())


def test_storage_budget(topology, tmp_path):
    _, consumers, weather = topology
    out_dir = tmp_path / "raw"
    out_dir.mkdir()
    for name, df in (
        ("substations", generate_substations()),
        ("consumers", consumers),
        ("weather", weather),
    ):
        df.to_parquet(out_dir / f"{name}.parquet", index=False, compression="zstd")
    generate_all_profiles(consumers, weather, out_dir / "profiles")
    total_bytes = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
    assert total_bytes <= STORAGE_BUDGET_MB * 1024 * 1024, total_bytes / 1024 / 1024
