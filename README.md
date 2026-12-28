# PaySift: payment risk analytics for internal audit

**Upload a file of payments and get a short list of payments and vendors to review first, with the reason for each one.**

Auditors can't check every payment. PaySift runs 12 standard audit tests on a payments file, such as duplicate payments and purchases split to avoid approval. It then ranks vendors so a reviewer knows where to start.

**[Live demo](https://paysift.streamlit.app)** · [How it works in detail](docs/methodology.md) · ![tests](https://github.com/affan-h/paysift/actions/workflows/tests.yml/badge.svg)

![Overview of City of Chicago payments](docs/images/overview.png)

## Key results

- **Real data:** PaySift cut 190,647 City of Chicago payments ($20.44B) to a review list of 5,172 (2.71%). Of these, 381 were flagged by several tests, so a reviewer starts there. For ordinary vendors the full list is $456.9M of $11.44B.
- **Accuracy, measured honestly:** on 10 made-up ledgers with 3,370 planted problems, 92% of the payments flagged by several tests were real planted problems. So were 34% of the review list as a whole, against 0.8% for picking at random. It found 69% of the planted duplicates, splits and unusually large payments. These ledgers were not used to choose the rules.
- **Fewer false alarms:** the split-payment rules cut false alarms from 49,882 to 2,249. The trade-off is that they find 50% of planted splits instead of 91%.
- **A data error caught:** Kansas City's documentation swaps two amount columns. Using the wrong one would overstate spending 17 times.

A flag is a reason to look, never a finding of fraud.

## How it works

```
payments file (CSV / Excel)
   1. Match columns      find the vendor, amount and date columns; the user confirms them
   2. Check quality      find unusable rows, repeated totals and incomplete months
   3. Clean names        "ACME Inc." and "Acme, Inc" become one vendor
   4. Add up lines       one check can cover several lines; the tests need whole payments
   5. Run 12 tests       11 are SQL queries, one function each (paysift/checks.py)
   6. Rank results       2 points per main test, 1 per supporting test
   7. Show results       web app and Excel report
```

**Main and supporting tests.** Six main tests point to a specific problem: exact duplicate, duplicate invoice, near duplicate, the same amount paid to a look-alike vendor record, split payment, unusually large. Only these put a payment on the review list. Six supporting tests, such as round amounts, are weak on their own and only add points.

**Ideas taken from real audit tools.** Several rules follow published audit guidance, with links in the [methodology](docs/methodology.md#what-i-took-from-real-audit-tools).

**Why points and not machine learning?** An auditor has to explain why a vendor is on the list, and there are no labelled examples of real errors to learn from.

![Why one vendor was flagged](docs/images/vendor.png)

## Built with

Python, SQL (DuckDB), pandas, Streamlit and Plotly, plus a small FastAPI service (`api/main.py`). Gemini is optional: it can suggest column matches and next steps for a review memo. It never sees payment values and cannot change a flag, score or number.

## Run it

Needs Python 3.12 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
streamlit run streamlit_app.py     # web app, with demo data included
pytest                             # tests
```

To reproduce the results from the saved data, run `validate.py`, `run_real.py` and `kc_amount_columns.py` in `scripts/`. `fetch_data.py` downloads newer data, which gives different numbers.

## Limitations

- Most payments flagged by only one test are false alarms, and some problems are missed. The list says where to look first.
- Accuracy is measured on made-up data only. Real payments have no answer key.
- The $10,000 approval limit is an assumption, because the cities don't publish theirs. You can change it in the app.
- The city data has no invoice numbers, bank details or approver names, which rules out some stronger tests.

Data comes from the City of Chicago and Kansas City, MO open data portals.
