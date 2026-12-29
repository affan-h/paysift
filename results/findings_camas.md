# Findings: Camas, WA (known duplicates)

Source: https://cityofcamas.demo.socrata.com/d/y49c-bs9k

Vendor payments with invoice numbers. The city labels some credits as money returned for a duplicate payment, so for those the right answer is known.

## Headline findings

- 619 of 22,267 payments (2.78%) are on the review list. 63 of them were flagged by several tests, so start there.
- For ordinary vendors that is $18.0M of $131.1M paid (13.7%). Pension funds, banks and public bodies are counted separately: $94.9K of $93.0M.
- 62 of 2,402 vendors are High priority. Start with EVERGREEN HOSPITALITY, which triggered 3 of the 12 tests.
- Ten vendors hold 90% of the flagged vendor money, led by ROTSCHY ($9.7M).
- 14 payments repeat the same vendor, amount and day as another payment, most often for EATWELL CAMAS (1).
- 1 groups of payments stay under the $10,000 approval limit but add up past it.
- 5 groups of vendors have almost identical names, such as DE NORA WATER TECHNOLOGIES and DENORA WATER TECHNOLOGIES.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | warn | 5 | 0 missing vendor, 0 unparseable amounts, 5 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | info | 86 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 1,092 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 3,662 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Payments under a catch-all vendor name | pass | 0 | Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. Ask for the real payee names. |
| Vendor names differing only by case, spacing or punctuation | info | 7 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 467 | 9% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |
| Incomplete periods (low monthly volume) | warn | 731 | Months with under half the usual volume: 2018-12, 2019-01, 2020-01, 2021-01, 2022-01, 2023-01. Best-covered period is 2019-02-01 to 2023-06-30. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Duplicate invoice number | main | 531 | 118 | $2.8M |
| Near duplicate (same vendor and amount within days) | main | 176 | 100 | $690.4K |
| Unusually large for this vendor | main | 169 | 59 | $16.2M |
| Exact duplicate (same vendor, amount and date) | main | 14 | 14 | $54.4K |
| Possible split payment around approval limit | main | 2 | 1 | $11.4K |
| Credit with no matching payment | supporting | 83 | 61 | $37.7K |
| New vendor with large first payment | supporting | 78 | 78 | $8.9M |
| Large round-number amount | supporting | 52 | 30 | $1.6M |
| Just below approval limit | supporting | 49 | 14 | $477.3K |
| Paid on a weekend or public holiday | supporting | 15 | 9 | $1.8M |
| Similar vendor name (possible duplicate vendor record) | supporting | 10 | 10 |  |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | EVERGREEN HOSPITALITY | 6 | High | Possible split payment around approval limit (2); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $11.4K |
| 2 | WHITNEY EQUIPMENT | 6 | High | Duplicate invoice number (1); Near duplicate (same vendor and amount within days) (1); Credit with no matching payment (1) | $11.1K |
| 3 | STRIVE WORKPLACE SOLUTIONS | 6 | High | Duplicate invoice number (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $2.7K |
| 4 | GRAINGER | 6 | High | Duplicate invoice number (4); Near duplicate (same vendor and amount within days) (3); Exact duplicate (same vendor, amount and date) (1) | $2.1K |
| 5 | STETTLER SUPPLY | 5 | High | Duplicate invoice number (2); Unusually large for this vendor (1); New vendor with large first payment (1) | $709.3K |
| 6 | TYLER TECHNOLOGIES | 5 | High | Near duplicate (same vendor and amount within days) (2); Unusually large for this vendor (2); New vendor with large first payment (1) | $691.3K |
| 7 | INLAND ENVIRONMENTAL RESOURCES | 5 | High | Unusually large for this vendor (4); Near duplicate (same vendor and amount within days) (1); Just below approval limit (10) | $113.8K |
| 8 | CITY OF CAMAS | 5 | High | Duplicate invoice number (5); Near duplicate (same vendor and amount within days) (1); Paid on a weekend or public holiday (1) | $49.7K |
| 9 | T MOBILE | 5 | High | Duplicate invoice number (13); Near duplicate (same vendor and amount within days) (1); Paid on a weekend or public holiday (1) | $6.9K |
| 10 | NW NATURAL | 5 | High | Duplicate invoice number (35); Near duplicate (same vendor and amount within days) (1); Just below approval limit (3) | $4.7K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 30 | 456 | 148 | 8.48 | 30.00 (x81), 300.00 (x49), 308.95 (x36) |
| 10 | 1,001 | 106 | 3.62 | 100.00 (x87), 10.00 (x27), 1,000.00 (x24) |
| 50 | 271 | 85 | 6.23 | 50.00 (x64), 500.00 (x43), 5,000.00 (x20) |
| 60 | 239 | 84 | 6.72 | 60.00 (x57), 600.00 (x38), 6,000.00 (x4) |
| 32 | 368 | 79 | 4.66 | 32.48 (x49), 325.00 (x18), 320.00 (x9) |

All flags are exceptions for review, not findings of fraud or error.
