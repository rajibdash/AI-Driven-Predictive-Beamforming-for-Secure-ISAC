#!/usr/bin/env python3
# Author: Rajib Dash
"""Storage as Parquet files, with the configuration next to them (docs/specs/records.md)."""
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from secure_isac import config
from secure_isac.records import (
    BeamDecision,
    BeamForecast,
    Evaluation,
    Observation,
    RecordError,
    load_records,
    new_file,
    save_records,
    save_run,
)
from tests.helpers.examples import decision, evaluation, forecast, observation


@pytest.mark.parametrize("kind, records", [
    (Observation, [observation(), observation(period_slots=160), observation(current_beam=3)]),
    (BeamForecast, [forecast(), forecast(mean_dbm=np.full(64, np.nan)), forecast(inference_us=5)]),
    (BeamDecision, [decision(), decision(reason="KEEP", data_sent=False)]),
    (Evaluation, [evaluation(), evaluation(regret=1 / 3)]),
])
def test_round_trip(tmp_path, kind, records):
    path = tmp_path / "records.parquet"
    save_records(path, records)
    loaded = load_records(path, kind)
    assert loaded == records
    assert all(type(r) is kind for r in loaded)
    assert path.with_suffix(".parquet.part").exists() is False


def test_existing_file_is_not_replaced(tmp_path):
    path = tmp_path / "records.parquet"
    save_records(path, [forecast()])
    with pytest.raises(FileExistsError):
        save_records(path, [forecast(inference_us=1)])
    assert load_records(path, BeamForecast) == [forecast()]


@pytest.mark.parametrize("records", [[], [forecast(), decision()]])
def test_file_holds_one_kind(tmp_path, records):
    with pytest.raises(RecordError, match="one kind"):
        save_records(tmp_path / "records.parquet", records)


def test_wrong_kind_or_version(tmp_path):
    path = tmp_path / "records.parquet"
    save_records(path, [forecast()])
    with pytest.raises(RecordError, match="BeamForecast"):
        load_records(path, BeamDecision)
    table = pq.read_table(path)
    meta = {**table.schema.metadata, b"schema_version": b"0.9"}
    pq.write_table(table.replace_schema_metadata(meta), tmp_path / "old.parquet")
    with pytest.raises(RecordError, match="0.9"):
        load_records(tmp_path / "old.parquet", BeamForecast)
    pq.write_table(pa.table({"a": [1]}), tmp_path / "other.parquet")
    with pytest.raises(RecordError, match="other.parquet"):
        load_records(tmp_path / "other.parquet", BeamForecast)


def test_changed_file_is_checked_again(tmp_path):
    path = tmp_path / "records.parquet"
    save_records(path, [decision()])
    table = pq.read_table(path)
    i = table.schema.get_field_index("beam_id")
    bad = table.set_column(i, table.schema.field(i), pa.array([99], pa.int64()))
    pq.write_table(bad, tmp_path / "bad.parquet")
    with pytest.raises(RecordError, match="beam_id"):
        load_records(tmp_path / "bad.parquet", BeamDecision)


def test_run_description(tmp_path, configs):
    experiment = config.load_experiment(configs / "experiment" / "h1_prediction.yaml")
    commit = "0123456789abcdef0123456789abcdef01234567"
    save_run(tmp_path / "run.yaml", experiment, commit)
    data = yaml.safe_load((tmp_path / "run.yaml").read_text("utf-8"))
    assert data["git_commit"] == commit
    assert data["schema_version"] == "1.0"
    c = data["configuration"]
    assert c["radio"]["carrier"]["tdd_pattern"] == "DDDSU"
    assert [p["name"] for p in c["policies"]] == ["P0", "P0-SSB", "P1"]
    assert c["measurement_periods_ms"] == [20, 40, 80, 160]
    with pytest.raises(FileExistsError):
        save_run(tmp_path / "run.yaml", experiment, commit)
    with pytest.raises(RecordError, match="commit"):
        save_run(tmp_path / "other.yaml", experiment, "main")
    # This repository uses SHA-256, with 64 characters. A shortened number is not enough.
    save_run(tmp_path / "sha256.yaml", experiment, 64 * "a")
    with pytest.raises(RecordError, match="commit"):
        save_run(tmp_path / "short.yaml", experiment, 50 * "a")


def test_an_error_leaves_no_file(tmp_path):
    """Neither the final name nor the one used while writing."""
    with pytest.raises(OSError, match="disk"), new_file(tmp_path / "a.txt") as part:
        part.write_text("half", "utf-8")
        raise OSError("the disk is full")
    assert list(tmp_path.iterdir()) == []
    with new_file(tmp_path / "a.txt") as part:
        part.write_text("all", "utf-8")
    assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]
