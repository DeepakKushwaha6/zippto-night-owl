"""Shared fixtures: build the pipeline outputs if they do not exist yet."""
from __future__ import annotations

import os
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplcfg")


def _ensure_pipeline() -> None:
    needed = [
        REPO / "outputs" / "answers.json",
        REPO / "outputs" / "verification.json",
        REPO / "outputs" / "experiment_results.json",
        REPO / "outputs" / "zippto.duckdb",
    ]
    if all(p.exists() for p in needed):
        return
    from db import run_sql_files
    import build_answers
    import exp_stats
    import verify_pandas

    con = run_sql_files()
    con.close()
    build_answers.build()
    exp_stats.run()
    ok = verify_pandas.run()
    assert ok, "pipeline self-verification failed"


@pytest.fixture(scope="session")
def con():
    _ensure_pipeline()
    import duckdb

    c = duckdb.connect(str(REPO / "outputs" / "zippto.duckdb"), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="session")
def answers():
    _ensure_pipeline()
    import json

    with open(REPO / "outputs" / "answers.json") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def verification():
    _ensure_pipeline()
    import json

    with open(REPO / "outputs" / "verification.json") as f:
        return json.load(f)
