# PaySift: payment risk analytics for internal audit

**Upload a file of payments and get a ranked list of vendors to review first, with the reason for each one.**

Auditors can't check every payment. PaySift runs 12 standard audit tests on a payments file, such as duplicate payments and purchases split to avoid approval. It then scores each vendor so the riskiest ones come first.

**[Live demo](https://paysift.streamlit.app)** · [How it works in detail](docs/methodology.md) · ![tests](https://github.com/affan-h/paysift/actions/workflows/tests.yml/badge.svg)

![Overview of City of Chicago payments](docs/images/overview.png)

## Key results

- **Real data:** in 220,577 City of Chicago payments worth $20.4B, PaySift flagged 16,153 payments (7.3%) worth $4.6B for review and ranked 377 vendors as high priority.
- **Tested accuracy:** I planted 254 anomalies in a synthetic ledger. Nine of the 12 tests found every planted case, and all of the top 10 ranked vendors had planted problems.
- **Fewer false alarms:** better split-payment rules cut flags from 5,153 to 114. The trade-off is that the test now finds 42% of planted splits instead of all of them.
- **A data error caught:** Kansas City's documentation swaps two amount columns. Using the wrong one would overstate spending 17 times.

A flag is a reason to look, never a finding of fraud.

## How it works

```
payments file (CSV / Excel)
   1. Match columns      find the vendor, amount and date columns; the user confirms them
   2. Check quality      find unusable rows, repeated totals and incomplete months
   3. Clean names        "ACME Inc." and "Acme, Inc" become one vendor
   4. Run 12 tests       mostly plain SQL, one function per test (paysift/checks.py)
   5. Score vendors      each test adds points, giving High / Medium / Low priority
   6. Show results       web app and Excel report
```

**Why points and not machine learning?** An auditor has to explain why a vendor is on the list, and there are no labelled examples of real fraud to learn from.

![Why one vendor was flagged](docs/images/vendor.png)

## Built with

Python, SQL (DuckDB), pandas, Streamlit and Plotly. There is also a small FastAPI service (`api/main.py`), and Gemini can optionally word the review memo and suggest column matches. Everything else works without an AI key.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
streamlit run streamlit_app.py     # web app, with demo data included
pytest                             # tests
```

To reproduce the results, run `fetch_data.py`, `validate.py`, `run_real.py` and `kc_amount_columns.py` in `scripts/`, in that order.

## Limitations

- The $10,000 approval limit is an assumption, because the cities don't publish theirs. You can change it in the app.
- Accuracy is measured on synthetic data only. Real data has no answer key.
- The city data has no invoice numbers, bank details or approver names, which rules out some stronger tests.

Data comes from the City of Chicago and Kansas City, MO open data portals.
