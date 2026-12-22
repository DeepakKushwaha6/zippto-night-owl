"""db.py - run the numbered DuckDB SQL files against a fresh database."""
from __future__ import annotations

import pathlib
import re

import duckdb

REPO = pathlib.Path(__file__).resolve().parent.parent
SQL_DIR = REPO / "sql"
OUT_DIR = REPO / "outputs"

SQL_FILES = [
    "01_raw_views.sql",
    "02_clean.sql",
    "03_economics.sql",
    "04_metrics.sql",
    "05_answers.sql",
    "06_experiment.sql",
    "07_bonus.sql",
    "08_dashboard_agg.sql",
]


def run_sql_files(db_path: pathlib.Path | None = None, files: list[str] | None = None) -> duckdb.DuckDBPyConnection:
    """Create a fresh database and execute every SQL file in order."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if db_path is None:
        db_path = OUT_DIR / "zippto.duckdb"
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    for name in (files or SQL_FILES):
        sql_path = SQL_DIR / name
        sql = sql_path.read_text()
        con.execute(sql)
    return con


def extract_answer_queries() -> dict[int, str]:
    """Pull the exact SQL text of each answer out of 05_answers.sql."""
    sql = (SQL_DIR / "05_answers.sql").read_text()
    out: dict[int, str] = {}
    for m in re.finditer(r"-- Q(\d+) BEGIN\n(.*?)-- Q\1 END", sql, re.S):
        out[int(m.group(1))] = m.group(2).strip()
    return out
