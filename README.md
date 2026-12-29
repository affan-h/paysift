# PaySift: payment risk analytics for internal audit

**Upload a file of payments and get a short list of payments and vendors to review first, with the reason for each one.**

Auditors can't check every payment. PaySift runs 12 standard audit tests on a payments file, such as duplicate payments and purchases split to avoid approval. It then ranks vendors so a reviewer knows where to start.

**[Live demo](https://paysift.streamlit.app)** · [How it works in detail](docs/methodology.md) · ![tests](https://github.com/affan-h/paysift/actions/workflows/tests.yml/badge.svg)

![PaySift checking Kansas City's 2025 payments, recorded on the live demo](docs/images/demo.gif)

## Key results

- **Real data:** PaySift cut 190,647 City of Chicago payments ($20.44B) to a review list of 5,505 (2.89%). Of these, 400 were flagged by several tests, so a reviewer starts there. For ordinary vendors the full list is $457.1M of $11.44B.
- **Accuracy on made-up data:** on 10 made-up ledgers with 3,353 planted problems, 80% of the payments flagged by several tests were planted problems (49% to 93% depending on the ledger). So were 30% of the review list as a whole, against 0.7% for picking at random. It found 71% of the planted duplicates, splits and unusually large payments. These ledgers were not used to choose the rules.
- **Checked against real duplicates:** two cities record the credits they got back for duplicate payments. PaySift found 21 of the 40 confirmed duplicates where both payments are in the file, up from 12 before I studied what it missed. In a third city, not used to improve the rules, it found 2 of 2, which is too few to prove much. Every case is in the live demo, under Corona and Camas. [Details](results/real_duplicates.md)
- **Fewer false alarms:** the split-payment rules cut false alarms from 48,651 to 2,739. The trade-off is that they find 53% of planted splits instead of 89%.
- **A data error caught:** Kansas City's documentation swaps two amount columns. Using the wrong one would overstate spending 17 times.

A flag is a reason to look, never a finding of fraud.

## How it works

```
payments file (CSV / Excel)
   1. Match columns      find the vendor, amount and date columns; the user confirms them
   2. Check quality      find unusable rows, repeated totals, incomplete months; leave out cancelled payments
   3. Clean names        "ACME Inc." and "Acme, Inc" become one vendor
   4. Add up lines       one check can cover several lines; the tests need whole payments
   5. Run 12 tests       11 are SQL queries, one function each (paysift/checks.py)
   6. Rank results       2 points per main test, 1 per supporting test
   7. Show results       web app (runs live, step by step) and Excel report
```

**Main and supporting tests.** Six main tests point to a specific problem: exact duplicate, duplicate invoice, near duplicate, the same amount paid to a look-alike vendor record, split payment, unusually large. Only these put a payment on the review list. Six supporting tests, such as round amounts, are weak on their own and only add points.

**Ideas taken from real audit tools.** Several rules follow published audit guidance, with links in the [methodology](docs/methodology.md#what-i-took-from-real-audit-tools).

**Why points and not machine learning?** An auditor has to explain why a vendor is on the list, and I found only a few dozen confirmed real errors, too few to learn from.

**The overview for the City of Chicago**

![Overview of City of Chicago payments](docs/images/overview.png)

**Why one vendor was flagged**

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

To reproduce the results from the saved data, run `validate.py`, `run_real.py` and `kc_amount_columns.py` in `scripts/`. `check_real_duplicates.py` downloads the Baton Rouge file first. `fetch_data.py` downloads newer data, which gives different numbers.

## Limitations

- Most payments flagged by only one test are false alarms, and some problems are missed. The list says where to look first.
- The check on real duplicates is small, and it only covers duplicates that a city noticed. How many flags on real data are false alarms is unknown.
- Catch-all vendor names such as "Miscellaneous Vendor" are not tested, because they stand for many different payees. The app shows how many payments that leaves out.
- The $10,000 approval limit is an assumption, because the cities don't publish theirs. You can change it in the app.
- None of the city files have bank details or approver names, and Chicago and Kansas City have no invoice numbers. That rules out some stronger tests.

Data comes from the City of Chicago and Kansas City, MO open data portals. The check on real duplicates uses data from Corona, CA, Camas, WA and Baton Rouge, LA.
