#!/usr/bin/env python3
"""run_all.py - rebuild every table, number, chart and report from raw CSVs.

Usage:  python run_all.py            # full pipeline (skips pytest)
        python run_all.py --with-tests   # also run the test suite at the end
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import time

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplcfg")

REPO = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "src"))


def step(msg: str) -> None:
    print(f"\n=== {msg} ===", flush=True)


def main() -> int:
    t0 = time.time()
    outputs = REPO / "outputs"
    outputs.mkdir(exist_ok=True)

    step("1/8  DuckDB pipeline (sql/01..08)")
    from db import run_sql_files

    con = run_sql_files()
    n_orders = con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]
    n_store_nights = con.execute("SELECT COUNT(*) FROM dim_store_nights").fetchone()[0]
    print(f"fact_orders rows            : {n_orders:,}")
    print(f"store-nights (stores x nights): {n_store_nights:,}")
    failed_checks = con.execute(
        "SELECT check_name, value, expected FROM dq_checks WHERE value <> expected"
    ).fetchall()
    if failed_checks:
        print("DQ CHECKS FAILED:")
        for c in failed_checks:
            print("   ", c)
        con.close()
        return 1
    print(f"dq_checks passed            : {con.execute('SELECT COUNT(*) FROM dq_checks').fetchone()[0]}")
    con.close()

    step("2/8  answers.json (answers + exact queries)")
    import build_answers

    build_answers.build()

    step("3/8  experiment statistics (src/exp_stats.py)")
    import exp_stats

    exp_stats.run()

    step("4/8  independent pandas recomputation (src/verify_pandas.py)")
    import verify_pandas

    ok = verify_pandas.run()
    if not ok:
        print("VERIFICATION FAILED: pandas and DuckDB answers differ.")
        return 1

    step("5/8  bonus analyses (src/bonus.py)")
    import bonus

    bonus.run()

    step("6/8  charts + ANSWERS.md (src/charts.py, src/build_md.py)")
    import charts
    import build_md

    charts.run()
    build_md.run()

    step("7/8  PDF report (report/Zippto_Report.pdf)")
    import build_report

    build_report.run()

    step("8/8  dashboard data check (outputs/*.parquet)")
    import pathlib as _p

    pq = sorted(outputs.glob("*.parquet"))
    for p in pq:
        print(f"  {p.name:34s} {p.stat().st_size/1024:8.1f} KB")
    if not pq:
        print("ERROR: no parquet outputs produced")
        return 1

    if "--with-tests" in sys.argv:
        step("tests (pytest)")
        r = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q"], cwd=REPO)
        if r.returncode != 0:
            return r.returncode

    print(f"\nALL DONE in {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
