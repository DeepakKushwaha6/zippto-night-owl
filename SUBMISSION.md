# SUBMISSION.md

## Links

| Deliverable | Link | Status |
|---|---|---|
| GitHub repository | _pending — sandbox has no GitHub credentials; exact steps in README §"Publishing"_ | pending (no secrets, compressed data; commit history still to be created) |
| Live dashboard (Streamlit Cloud) | _pending — needs your Streamlit login; exact steps in README §"Publishing"_ | pending (runs locally: `python -m streamlit run app.py`, tested) |
| Report (CFO memo p1 + M1–M4, M7, bonus) | `report/Zippto_Report.pdf` | ready, 9 pages, every page opened and layout-checked |
| The 12 answers | `ANSWERS.md` | ready, each with exact query, definition, denominator |
| Full walkthrough | `WALKTHROUGH.md` | ready (cleaning, hand-worked example, every test, 25 Q&A) |
| Honest mistake log | `AI_LOG.md` | ready (10 real mistakes + owner-check section) |
| Assumptions | `ASSUMPTIONS.md` | ready |

## 3-line summary (< 600 characters)

```
Decision: FIX — night orders lose INR 21.52 each since launch (-INR 6.32L incl. INR 20.61L store cost) vs +INR 97.17 by day; break-even 47.2 orders/store-night vs 32.7 actual; worst city Hyderabad (-INR 52.14).
Experiment: free delivery lifted night orders/user +14.85% (p<2e-10; night conversion not significant) but cut margin/user -INR 7.47 (p=0.02); lift fades to zero by week 15 — keep nights above break-even or reprice.
Verified 31/31 pandas checks + 31/31 tests: report/Zippto_Report.pdf, ANSWERS.md, app.py; GitHub + Streamlit links pending your login (steps in README).
```
