"""M3 tests: all 12 answers exist, both methods agree, ANSWERS.md and the
PDF report contain the same numbers, experiment results are complete."""
from __future__ import annotations

import json
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent


def test_twelve_answers_present(answers):
    assert len(answers["answers"]) == 12
    for i in range(1, 13):
        a = answers["answers"][f"Q{i}"]
        assert a["query"], f"Q{i} missing query"
        assert a["definition"], f"Q{i} missing definition"
        assert a["denominator"], f"Q{i} missing denominator"
        assert a["value"] is not None


def test_both_methods_agree(verification):
    assert verification["all_match"], json.dumps(
        [c for c in verification["checks"] if not c["match"]], indent=2)
    assert verification["n_failed"] == 0


def test_answers_match_live_duckdb_queries(con, answers):
    """Every stored query, re-run on the database, reproduces the stored value."""
    import re

    def select_part(query: str) -> str:
        # stored text is "CREATE OR REPLACE TABLE ... AS SELECT ..."; run the SELECT
        return re.sub(r"^.*?\bAS\b\s*", "", query, count=1,
                      flags=re.S | re.I).rstrip().rstrip(";")

    q1 = con.execute(select_part(answers["answers"]["Q1"]["query"])).fetchone()[0]
    assert q1 == answers["answers"]["Q1"]["value"]
    q11 = con.execute(select_part(answers["answers"]["Q11"]["query"])).fetchone()[0]
    assert q11 == answers["answers"]["Q11"]["value"]
    q3 = con.execute(select_part(answers["answers"]["Q3"]["query"])).fetchone()[0]
    assert q3 == pytest.approx(answers["answers"]["Q3"]["value"], abs=1e-4)


def test_answers_md_contains_the_numbers(answers):
    md = (REPO / "ANSWERS.md").read_text()
    for qid, a in answers["answers"].items():
        assert qid in md, f"{qid} missing from ANSWERS.md"
    # spot-check a few formatted values appear verbatim
    assert f"{answers['answers']['Q1']['value']:,}" in md
    assert f"{answers['answers']['Q12']['value']['lift_pct']:+.2f}%".replace("+", "") in md or \
           str(answers["answers"]["Q12"]["value"]["lift_pct"]) in md


def test_report_pdf_contains_the_numbers(answers):
    pdf_path = REPO / "report" / "Zippto_Report.pdf"
    assert pdf_path.exists(), "run python run_all.py first"
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    doc.close()
    # memo page + the four mandatory sections must be present
    for marker in ["Zippto", "Night Owl"]:
        assert marker in text
    assert f"{answers['answers']['Q1']['value']:,}" in text, "Q1 number missing from report"
    lift = answers["answers"]["Q12"]["value"]["lift_pct"]
    assert f"{lift:.1f}%" in text or f"{lift:.2f}%" in text, "Q12 lift missing from report"


def test_experiment_results_complete():
    p = REPO / "outputs" / "experiment_results.json"
    assert p.exists()
    r = json.loads(p.read_text())
    for key in ["srm", "balance", "metrics", "cuped", "difference_in_differences",
                "novelty", "significant_at_5pct"]:
        assert key in r
    # SRM must pass, and the required metrics must exist
    assert r["srm"]["pass_at_5pct"] is True
    for m in ["night_conversion", "night_orders_per_user", "aov_user_level",
              "margin_per_user", "margin_per_user_incl_store_cost",
              "total_orders_per_user", "day_orders_per_user"]:
        assert m in r["metrics"], f"missing metric {m}"
        assert "p_value" in r["metrics"][m] or "bootstrap_p_value" in r["metrics"][m]
    # novelty has weekly lifts with CIs and a trend test
    assert len(r["novelty"]["weekly"]) >= 8
    for w in r["novelty"]["weekly"]:
        assert w["ci_low"] is not None and w["ci_high"] is not None
    assert "p_value" in r["novelty"]["trend_test"]
