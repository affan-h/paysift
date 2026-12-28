# Findings: Kansas City, MO vendor payments 2025

Source: https://data.kcmo.org/Finance/Vendor-Payments-Calendar-Year-2025/u8bc-eqh2

Rows are distribution lines of a payment (one check can pay many vouchers and accounts). The portal describes payment_amount as the check total, but it is the line amount: sum_amount is the check total repeated on every line and adds up to about 17x the city's real spend. Most credit lines are pension-trustee wire netting and contract retainage inside payments that still net positive; these are treated as routine.

## Headline findings

- 709 of 30,173 payments (2.35%) are on the review list. 38 of them were flagged by several tests, so start there.
- For ordinary vendors that is $41.1M of $1.36B paid (3.0%). Pension funds, banks and public bodies are counted separately: $121.5K of $727.5M.
- 31 of 5,996 vendors are High priority. Start with ECONOMIC DEVELOPMENT, which triggered 4 of the 12 tests.
- Ten vendors hold 60% of the flagged vendor money, led by SP PLUS ($10.5M).
- 301 payments repeat the same vendor, amount and day as another payment, most often for KANSAS CITY MUNICIPAL COURT (13).
- 22 groups of payments stay under the $10,000 approval limit but add up past it.
- 22 groups of vendors have almost identical names, such as ECONOMIC DEVELOPMENT and ECONOMIC DEVELOPMT.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | warn | 1,412 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 15,115 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 9 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Payments under a catch-all vendor name | pass | 0 | Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. Ask for the real payee names. |
| Vendor names differing only by case, spacing or punctuation | info | 28 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 608 | 5% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Exact duplicate (same vendor, amount and date) | main | 301 | 154 | $252.7K |
| Unusually large for this vendor | main | 205 | 94 | $36.4M |
| Near duplicate (same vendor and amount within days) | main | 129 | 113 | $3.7M |
| Possible split payment around approval limit | main | 85 | 20 | $498.5K |
| Same amount paid to a look-alike vendor record | main | 1 | 1 | $420.5K |
| Large round-number amount | supporting | 595 | 404 | $73.1M |
| New vendor with large first payment | supporting | 77 | 77 | $70.9M |
| Just below approval limit | supporting | 75 | 25 | $732.3K |
| Similar vendor name (possible duplicate vendor record) | supporting | 47 | 47 |  |
| Credit with no matching payment | supporting | 38 | 16 | $182.8K |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | ECONOMIC DEVELOPMENT | 6 | High | Same amount paid to a look-alike vendor record (1); Near duplicate (same vendor and amount within days) (1); Large round-number amount (3) | $841.0K |
| 2 | A AND S MECHANICAL HVAC | 6 | High | Unusually large for this vendor (3); Near duplicate (same vendor and amount within days) (1); Large round-number amount (3) | $126.3K |
| 3 | MISSOURI MUNICIPAL LEAGUE | 6 | High | Exact duplicate (same vendor, amount and date) (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $46.3K |
| 4 | NATIONAL LEAGUE OF CITIES | 6 | High | Exact duplicate (same vendor, amount and date) (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $29.7K |
| 5 | ADHOC GROUP AGAINST CRIME | 5 | High | Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1); Just below approval limit (5) | $2.1M |
| 6 | ALL CITY MANAGEMENT | 5 | High | Possible split payment around approval limit (4); Unusually large for this vendor (3); Just below approval limit (3) | $1.6M |
| 7 | BIKE SHARE KC | 5 | High | Unusually large for this vendor (3); Near duplicate (same vendor and amount within days) (1); Large round-number amount (1) | $275.3K |
| 8 | OPEN DOORS FOUNDATION | 5 | High | Unusually large for this vendor (2); Near duplicate (same vendor and amount within days) (1); Large round-number amount (2) | $129.8K |
| 9 | EVENERGY | 5 | High | Unusually large for this vendor (2); Exact duplicate (same vendor, amount and date) (1); Large round-number amount (2) | $127.2K |
| 10 | FELDMAN 30TH STREET | 5 | High | Possible split payment around approval limit (3); Exact duplicate (same vendor, amount and date) (1); Large round-number amount (2) | $24.1K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 50 | 627 | 375 | 23.71 | 50.00 (x237), 500.00 (x90), 5,000.00 (x82) |
| 10 | 1,542 | 330 | 9.67 | 100.00 (x210), 1,000.00 (x99), 10,000.00 (x87) |
| 15 | 1,016 | 195 | 6.9 | 150.00 (x150), 15.00 (x56), 1,500.00 (x56) |
| 25 | 664 | 165 | 7.44 | 25.00 (x95), 2,500.00 (x83), 250.00 (x47) |
| 30 | 569 | 152 | 7.48 | 30.00 (x73), 300.00 (x60), 3,000.00 (x42) |

All flags are exceptions for review, not findings of fraud or error.
