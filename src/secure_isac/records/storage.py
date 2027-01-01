# Author: Rajib Dash
"""Store records as Parquet files, and the description of a run as YAML.

An existing file is never replaced, so that no result is lost.
"""
import hashlib
import re
from dataclasses import asdict, fields
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .base import SCHEMA_VERSION, STEPS, RecordError, require

ARROW = {bool: pa.bool_(), int: pa.int64(), float: pa.float64(), str: pa.string(),
         np.bool_: pa.bool_(), np.int64: pa.int64(), np.float32: pa.float32()}


def _schema(kind):
    """Parquet columns of a record type. Kind and version are stored in the file."""
    columns = []
    for f in fields(kind):
        column = ARROW[f.metadata["kind"]]
        for size in reversed(f.metadata["shape"]):  # innermost dimension first
            column = pa.list_(column) if size == STEPS else pa.list_(column, size)
        columns.append(pa.field(f.name, column, nullable=False))
    return pa.schema(columns, {"record": kind.__name__, "schema_version": SCHEMA_VERSION})


def _plain(value):
    """Arrays become nested lists, which PyArrow can store."""
    return value.tolist() if isinstance(value, np.ndarray) else value


def _new_file(path):
    """Refuse an existing file, and return the name used while writing."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} exists and is not replaced")
    return path, path.with_name(path.name + ".part")


def save_records(path, records):
    """Write records of one kind to a new Parquet file."""
    records = list(records)
    require(len({type(r) for r in records}) == 1, "a file must hold records of one kind")
    schema = _schema(type(records[0]))
    columns = [pa.array([_plain(getattr(r, f.name)) for r in records], f.type) for f in schema]
    path, part = _new_file(path)
    pq.write_table(pa.Table.from_arrays(columns, schema=schema), part)
    part.rename(path)  # a stopped run leaves no incomplete file under the final name


def load_records(path, kind):
    """Read a file written by save_records. Every record is checked again."""
    table = pq.read_table(path)
    found = table.schema.metadata or {}
    name, version = (found.get(k, b"none").decode() for k in (b"record", b"schema_version"))
    require((name, version) == (kind.__name__, SCHEMA_VERSION),
            f"{path} holds {name} in version {version}, and not {kind.__name__} "
            f"in version {SCHEMA_VERSION}")
    types = {f.name: f.metadata for f in fields(kind)}
    records = []
    for row in table.to_pylist():
        for column, value in row.items():
            meta = types.get(column)
            if meta and meta["shape"] and meta["kind"] is not str:
                row[column] = np.array(value, meta["kind"])
        try:
            records.append(kind(**row))
        except (TypeError, RecordError) as error:  # wrong columns, or a broken rule
            raise RecordError(f"{path}: {error}") from error
    return records


def checksum(path):
    """SHA-256 of a file, which shows later if it is still the same."""
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def save_run(path, configuration, git_commit):
    """Write the configuration of a run and the Git commit of the code to a new YAML file."""
    require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", git_commit),
            "the Git commit must be given with all 40 (SHA-1) or 64 (SHA-256) characters")
    data = {"schema_version": SCHEMA_VERSION, "git_commit": git_commit,
            "configuration": _lists(asdict(configuration))}
    path, part = _new_file(path)
    part.write_text(yaml.safe_dump(data, sort_keys=False), "utf-8")
    part.rename(path)


def _lists(value):
    """YAML has no tuples, so they become lists."""
    if isinstance(value, dict):
        return {k: _lists(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_lists(v) for v in value]
    return value
