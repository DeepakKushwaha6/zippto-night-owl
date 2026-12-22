# Zippto Night Owl — are late-night orders making or losing money?

End-to-end analysis of ~340k raw order rows: cleaning, unit economics, the 12
answers, the night free-delivery experiment, a Streamlit dashboard, a one-page
CFO memo and a full report — all rebuilt by **one command**, with no number
typed by hand.

## Quick start (clean clone)

```bash
git clone <repo-url> zippto-night-owl && cd zippto-night-owl
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run_all.py --with-tests      # rebuilds everything + runs all 31 tests
python -m streamlit run app.py      # dashboard on http://localhost:8501
```

`run_all.py` fails loudly if any data-quality check or the independent pandas
re-computation of the 12 answers disagrees.

## The answer in one paragraph

**Night orders lose money.** Since launch (28 Sep – 22 Nov 2026) the 00:00–04:00
band runs at **−INR 21.52 per order** (variable margin +INR 14.3L minus fixed
night store cost of INR 20.61L → −INR 6.32L), against **+INR 97.17 per order in
the day**. Hyderabad is the worst city (−INR 52.14/night order). A night order
needs **47.2 orders per store-night** to break even; the average store-night does
32.7. The free-delivery experiment lifted night orders per user **+14.85%** (+0.097;
night conversion barely moved, p = 0.38) (p ≈ 1.7e-10) but cut contribution margin **−INR 7.47
per assigned user** (p = 0.02), and the lift decays to ~0 by week 15. Recommendation
(see the memo, page 1 of the report): **FIX — keep night delivery only where the
night clears break-even, or reprice.**

## Layout

| Path | What it is |
|---|---|
| `data/` | supplied inputs (gzip-compressed CSVs, cost sheet, questions.md) |
| `sql/01..08` | all DuckDB SQL: raw views → cleaning → economics → metrics → answers → experiment → bonus → exports |
| `src/` | Python that only runs SQL, stats, verification, charts, docs |
| `tests/` | 31 pytest checks (reconciliation, formulas, answers, dashboard) |
| `outputs/` | everything generated: `zippto.duckdb`, parquet/CSV, JSON results |
| `report/Zippto_Report.pdf` | CFO memo (page 1) + M1–M4, M7, bonus |
| `ANSWERS.md` | the 12 answers, each with exact query, definition, denominator |
| `WALKTHROUGH.md` | cleaning decisions, hand-worked example, every test, 25 Q&A |
| `AI_LOG.md` | real mistakes made and fixed + owner-check section |
| `ASSUMPTIONS.md` | every ambiguous choice and its effect on numbers |
| `SUBMISSION.md` | links + 3-line summary |

## Key numbers (all from `outputs/`, none hand-typed)

- Raw 340,249 → **316,981 delivered** orders (−1,133 byte-dups, −2,569 repeated
  ids, −900 test, −8,661 cancelled); refunds 10,128 → 10,005 distinct.
- Night share of orders since launch: **16.89%**; night AOV ₹475 vs day ₹575.
- Night margin/order **−₹21.52** (incl. store cost) vs day **+₹97.17**.
- Break-even **47.2** night orders per store-night vs 32.7 actual (896 store-nights).
- Experiment ITT: night orders/user 0.650 → 0.747, lift **+14.85%** (SRM p = 0.34);
  margin/user **−₹7.47** (95% CI −13.77 to −1.16, p = 0.020).
- All 12 answers verified **31/31** against an independent pandas re-computation.

## Publishing (GitHub + Streamlit Cloud)

The sandbox has no GitHub credentials, so these two steps need your login —
everything else in the repo is finished and tested:

1. **GitHub**: create an empty public repo named `zippto-night-owl` (web UI or
   `gh repo create zippto-night-owl --public --source=. --push` from a machine
   where you are already logged in), then from this directory:
   `git remote add origin <repo-url> && git push -u origin main`.
   No secrets are committed (`.gitignore` excludes `.streamlit/secrets.toml`,
   venvs, caches; `outputs/zippto.duckdb` is excluded as regenerable, while the
   parquet/JSON/CSV exports the dashboard needs are committed).
2. **Streamlit Community Cloud**: app → *Create app* → point at the repo,
   main file `app.py`, Python version matching `requirements.txt` (3.13). The
   committed `outputs/*.parquet` are enough for the app to run without a build
   step. Optional LLM "Ask the data": add `OPENAI_API_KEY` under
   *App settings → Secrets* (never commit it; see `.streamlit/secrets.toml.example`).

## Tests

```bash
python run_all.py --with-tests     # or: python -m pytest tests/ -q
```

31 tests: row-count reconciliation per cleaning step, unique order_id, no test
rows, only 4 cities, store-nights = stores × nights, margin totals at
order/city/hour level, every stored answer query re-run live, ANSWERS.md and the
PDF contain the same numbers, dashboard filter rules (incl. empty selection).
