# SUBMISSION.md

## Links

- **Repo:** https://github.com/DeepakKushwaha6/zippto-night-owl
- **Report:** https://github.com/DeepakKushwaha6/zippto-night-owl/blob/main/report/Zippto_Report.pdf
- **Dashboard:** https://zippto-night-owl-deepak-dgxel9mc3awgmgbrafzgtp.streamlit.app/

## Checklist

| Form tick-box | Evidence |
|---|---|
| Repo public, with commits across the days | Public GitHub repository verified via `curl` (HTTP 200). Real commit dates from `git log` (all on `2026-12-22`, IST): `af30a90` (`2026-12-22 13:32:02 +0530` — Initial commit: Zippto Night-Owl analytics, report, and dashboard), `6486201` (`2026-12-22 14:41:03 +0530` — Add submission links), plus the submission/log/study-guide commits on `2026-12-22`. (Note: commit history is on `2026-12-22` only; no backdating.) |
| Dashboard opens without login, filters work | Live URL tested with `curl -s -L` with cookie jar (`-c`/`-b`): follows 3 anonymous session-cookie redirects (`303` -> `share.streamlit.io/-/auth/app` -> dashboard) and returns HTTP `200` serving the Streamlit app HTML without a login wall (interactive browser incognito check left for owner). Filter logic verified locally via `pytest tests/test_dashboard.py` (9 tests: empty selection returns 0 rows, `None` = all, city/band/week filters, store-cost rule under filters, drill-down totals) and Streamlit `AppTest` on `app.py` (0 exceptions on full load and after filtering to City=`Hyderabad`, Band=`00-04`: 5,061 orders, INR -52.14/order). |
| Report answers all 12 questions | `ANSWERS.md` lists all 12 questions (Q1–Q12) with exact SQL queries (`sql/05_answers.sql`), definitions, and denominators, generated directly from `outputs/answers.json` and cross-checked in `report/Zippto_Report.pdf`. |
| CFO memo is page 1 of the report | Verified `report/Zippto_Report.pdf` (9 pages total): page 1 is `Zippto - Night Owl: CFO memo (data through 22 Nov 2026)` with Decision (`FIX`), three evidence bullets, risks, and next thresholds. |
| Queries in the repo match the report numbers | Verified via `python run_all.py --with-tests`: DuckDB pipeline passed 15/15 `dq_checks`, independent pandas recomputation (`src/verify_pandas.py`) passed 31/31 checks (0 failed), and `pytest tests/` passed 31/31 tests (including live SQL re-execution and PDF text checks). |

## What you built, in 3 lines

Cleans 340,249 raw rows (UTC->IST, duplicates, test, cancelled, refunds) into 316,981 delivered orders in DuckDB SQL and answers all 12 questions (31/31 verified).
Night delivery loses INR 21.52/order after INR 20.61L store cost vs +INR 97.17 by day (Hyderabad worst at -INR 52.14); free delivery lifts night orders/user +14.85% but cuts margin/user INR 7.47 and fades to ~0 by week 15.
Built with DuckDB, Python and Streamlit; next: run a 4-week free-delivery holdout and cut Hyderabad night stores from 4 to 2 if it misses +20%.
