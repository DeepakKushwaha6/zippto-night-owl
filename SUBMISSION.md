# SUBMISSION.md

## Links

| Deliverable | Link | Status |
|---|---|---|
| GitHub repository | https://github.com/DeepakKushwaha6/zippto-night-owl | live (HTTP 200) |
| Report (CFO memo p1 + M1–M4, M7, bonus) | https://github.com/DeepakKushwaha6/zippto-night-owl/blob/main/report/Zippto_Report.pdf | live (HTTP 200; `report/Zippto_Report.pdf`, 9 pages, layout-checked) |
| Live dashboard (Streamlit Cloud) | https://zippto-night-owl-deepak-dgxel9mc3awgmgbrafzgtp.streamlit.app/ | live (HTTP 200, loads without login) |
| The 12 answers | `ANSWERS.md` | ready, each with exact query, definition, denominator |
| Full walkthrough | `WALKTHROUGH.md` | ready (cleaning, hand-worked example, every test, 25 Q&A) |
| Honest mistake log | `AI_LOG.md` | ready (10 real mistakes + owner-check section) |
| Assumptions | `ASSUMPTIONS.md` | ready |

## 3-line summary (< 600 characters)

```
Decision: FIX — night orders lose INR 21.52 each since launch (-INR 6.32L incl. INR 20.61L store cost) vs +INR 97.17 by day; break-even 47.2 orders/store-night vs 32.7 actual; worst city Hyderabad (-INR 52.14).
Experiment: free delivery lifted night orders/user +14.85% (p<2e-10; night conversion not significant) but cut margin/user -INR 7.47 (p=0.02); lift fades to zero by week 15 — keep nights above break-even or reprice.
Verified 31/31 pandas checks + 31/31 tests: report/Zippto_Report.pdf, ANSWERS.md, app.py; GitHub, report, and Streamlit links live above.
```
