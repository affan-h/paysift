# Findings: Synthetic ledger with planted problems

Source: scripts/validate.py (seed 301)

Made-up data with known problems planted in it, used to measure accuracy. See results/validation.md.

## Headline findings

- 456 of 46,237 payments (0.99%) are on the review list. 101 of them were flagged by several tests, so start there.
- For ordinary vendors that is $9.9M of $227.7M paid (4.3%). Pension funds, banks and public bodies are counted separately: $0.00 of $0.00.
- 81 of 543 vendors are High priority. Start with REDWOOD ELECTRIC, which triggered 6 of the 12 tests.
- Ten vendors hold 53% of the flagged vendor money, led by DELTA BUILDERS GROUP ($1.6M).
- 66 payments repeat the same vendor, amount and day as another payment, most often for BLUEWATER BUILDERS (2).
- 43 groups of payments stay under the $10,000 approval limit but add up past it.
- 13 groups of vendors have almost identical names, such as EVERGREEN ELECTRIC and EVERGREEN ELECTRICC O.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | pass | 0 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 83 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 1 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Payments under a catch-all vendor name | pass | 0 | Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. Ask for the real payee names. |
| Vendor names differing only by case, spacing or punctuation | info | 2 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 0 | 0% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Possible split payment around approval limit | main | 174 | 37 | $898.6K |
| Unusually large for this vendor | main | 131 | 86 | $8.2M |
| Duplicate invoice number | main | 110 | 89 | $288.9K |
| Exact duplicate (same vendor, amount and date) | main | 66 | 62 | $607.9K |
| Near duplicate (same vendor and amount within days) | main | 44 | 40 | $117.0K |
| Same amount paid to a look-alike vendor record | main | 5 | 5 | $25.2K |
| Large round-number amount | supporting | 380 | 33 | $5.6M |
| Just below approval limit | supporting | 233 | 59 | $2.3M |
| Paid on a weekend or public holiday | supporting | 136 | 30 | $422.6K |
| Credit with no matching payment | supporting | 47 | 43 | $101.5K |
| Similar vendor name (possible duplicate vendor record) | supporting | 26 | 26 |  |
| New vendor with large first payment | supporting | 15 | 15 | $495.2K |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | REDWOOD ELECTRIC | 9 | High | Unusually large for this vendor (7); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $118.1K |
| 2 | LAKESHORE SOFTWARE | 9 | High | Possible split payment around approval limit (16); Duplicate invoice number (2); Near duplicate (same vendor and amount within days) (1) | $81.0K |
| 3 | VANTAGE SUPPLY | 9 | High | Duplicate invoice number (3); Unusually large for this vendor (3); Exact duplicate (same vendor, amount and date) (2) | $76.5K |
| 4 | NORTHSTAR OFFICE PRODUCTS | 9 | High | Duplicate invoice number (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $62.7K |
| 5 | LAKESHORE UNIFORMS | 9 | High | Possible split payment around approval limit (3); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $16.2K |
| 6 | EVERGREEN ELECTRIC | 8 | High | Duplicate invoice number (1); Unusually large for this vendor (1); Just below approval limit (5) | $255.4K |
| 7 | HORIZON PAVING GROUP | 8 | High | Possible split payment around approval limit (12); Duplicate invoice number (2); Near duplicate (same vendor and amount within days) (1) | $79.8K |
| 8 | PATRIOT TOWING | 8 | High | Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1); Unusually large for this vendor (1) | $74.5K |
| 9 | PIONEER LEGAL SERVICES | 8 | High | Possible split payment around approval limit (8); Exact duplicate (same vendor, amount and date) (2); Duplicate invoice number (2) | $40.2K |
| 10 | LAKESHORE PAVING | 8 | High | Duplicate invoice number (2); Exact duplicate (same vendor, amount and date) (1); Unusually large for this vendor (1) | $25.7K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 15 | 1,404 | 108 | 3.04 | 15,000.00 (x46), 1,526.13 (x24), 15,773.91 (x23) |
| 17 | 1,238 | 91 | 2.69 | 17,000.00 (x23), 1,712.17 (x19), 1,792.47 (x16) |
| 30 | 744 | 86 | 3.35 | 3,000.00 (x97), 3,029.12 (x23), 303.48 (x11) |
| 40 | 566 | 70 | 3.15 | 4,000.00 (x92), 4,015.96 (x13), 407.79 (x10) |
| 80 | 319 | 70 | 4.39 | 807.46 (x23), 804.60 (x13), 807.42 (x10) |

All flags are exceptions for review, not findings of fraud or error.
