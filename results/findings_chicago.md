# Findings: City of Chicago vendor payments

Source: https://data.cityofchicago.org/Administration-Finance/Payments/s4vu-giwb

Payment-level rows only (older years are rolled up per vendor and contract). The data quality step finds that detailed coverage is only complete from January 2025, so the analysis is restricted to that period. No invoice numbers are published.

## Headline findings

- 5,505 of 190,647 payments (2.89%) are on the review list. 400 of them were flagged by several tests, so start there.
- For ordinary vendors that is $457.1M of $11.44B paid (4.0%). Pension funds, banks and public bodies are counted separately: $933.9M of $9.00B.
- 315 of 25,809 vendors are High priority. Start with CENTER FOR CHANGING LIVES, which triggered 5 of the 12 tests.
- Ten vendors hold 53% of the flagged vendor money, led by GENUINE PARTS ($68.1M).
- 1,893 payments repeat the same vendor, amount and day as another payment, most often for AT AND T (89).
- 231 groups of payments stay under the $10,000 approval limit but add up past it.
- 141 groups of vendors have almost identical names, such as CHICAGO TRANSITY AUTHORITY and CHICAGO TRANSIT AUTHORITY.
- 151,409 rows from months with incomplete data were left out.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %m/%d/%Y. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | info | 12 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 424 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 2,520 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Payments under a catch-all vendor name | info | 4 | Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. Ask for the real payee names. |
| Vendor names differing only by case, spacing or punctuation | info | 709 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 7,994 | 40% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |
| Incomplete periods (low monthly volume) | warn | 151,409 | Months with under half the usual volume: 2022-01, 2022-05, 2022-06, 2022-07, 2022-08, 2022-09 .... Best-covered period is 2025-01-01 to 2026-11-30. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Exact duplicate (same vendor, amount and date) | main | 1,893 | 571 | $963.7M |
| Near duplicate (same vendor and amount within days) | main | 1,381 | 697 | $56.0M |
| Possible split payment around approval limit | main | 1,289 | 121 | $6.9M |
| Unusually large for this vendor | main | 1,122 | 349 | $374.7M |
| Same amount paid to a look-alike vendor record | main | 43 | 11 | $1.3M |
| Large round-number amount | supporting | 3,826 | 1,865 | $998.5M |
| Credit with no matching payment | supporting | 390 | 133 | $1.2M |
| Similar vendor name (possible duplicate vendor record) | supporting | 288 | 288 |  |
| New vendor with large first payment | supporting | 148 | 148 | $239.3M |
| Just below approval limit | supporting | 135 | 43 | $1.3M |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | CENTER FOR CHANGING LIVES | 8 | High | Exact duplicate (same vendor, amount and date) (12); Unusually large for this vendor (6); Near duplicate (same vendor and amount within days) (3) | $142.1K |
| 2 | SOUTH SHORE CHAMBER COMMUNITY DEVELOPMENT | 7 | High | Unusually large for this vendor (5); Exact duplicate (same vendor, amount and date) (2); Near duplicate (same vendor and amount within days) (1) | $2.1M |
| 3 | TOGETHER CHICAGO | 7 | High | Unusually large for this vendor (16); Exact duplicate (same vendor, amount and date) (15); Near duplicate (same vendor and amount within days) (4) | $769.5K |
| 4 | COMMUNITY BUILDERS | 7 | High | Exact duplicate (same vendor, amount and date) (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $706.1K |
| 5 | CIRC ESTEEM | 7 | High | Near duplicate (same vendor and amount within days) (7); Exact duplicate (same vendor, amount and date) (5); Unusually large for this vendor (2) | $562.4K |
| 6 | METROPOLITAN FAMILY SERVICES | 7 | High | Exact duplicate (same vendor, amount and date) (81); Near duplicate (same vendor and amount within days) (17); Same amount paid to a look-alike vendor record (2) | $226.8K |
| 7 | UNION LEAGUE BOYS AND GIRLS CLUBS | 7 | High | Exact duplicate (same vendor, amount and date) (8); Near duplicate (same vendor and amount within days) (2); Unusually large for this vendor (1) | $104.6K |
| 8 | FAR SOUTH COMMUNITY DEVELOPMENT | 7 | High | Exact duplicate (same vendor, amount and date) (5); Near duplicate (same vendor and amount within days) (4); Unusually large for this vendor (2) | $66.0K |
| 9 | AMERICAN IMMUNIZATION REGISTRY ASSOCIATION | 7 | High | Exact duplicate (same vendor, amount and date) (1); Near duplicate (same vendor and amount within days) (1); Unusually large for this vendor (1) | $52.0K |
| 10 | LOEVY AND LOEVY ATTORNEYS AT LAW | 6 | High | Possible split payment around approval limit (16); Near duplicate (same vendor and amount within days) (3); Large round-number amount (76) | $20.4M |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 50 | 9,612 | 7,977 | 198.12 | 50.00 (x5553), 500.00 (x2281), 5,000.00 (x262) |
| 15 | 8,120 | 2,791 | 38.78 | 1,550.00 (x1934), 1,500.00 (x1501), 150.00 (x360) |
| 77 | 3,097 | 2,032 | 62.4 | 775.00 (x2272), 7,779.83 (x14), 7,700.00 (x13) |
| 75 | 2,590 | 1,496 | 45.36 | 750.00 (x1483), 75.00 (x156), 75,000.00 (x95) |
| 30 | 4,186 | 1,479 | 28.61 | 300.00 (x1713), 3,000.00 (x251), 30,000.00 (x85) |

All flags are exceptions for review, not findings of fraud or error.
