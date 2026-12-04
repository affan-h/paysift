# Findings: City of Chicago vendor payments

Source: https://data.cityofchicago.org/Administration-Finance/Payments/s4vu-giwb

Payment-level rows only (older years are rolled up per vendor and contract). The data quality step finds that detailed coverage is only complete from January 2025, so the analysis is restricted to that period. No invoice numbers are published.

## Headline findings

- Analysed 220,577 payments to 25,838 vendors worth $20.44B, 02 Jan 2025 to 30 Nov 2026. 151,409 rows outside the best-covered period were left out by the data quality step.
- 16,153 payments (7.32%) worth $4.60B are exceptions for review, across 3,617 vendors; 377 vendors are High priority.
- Top of the review list: AT AND T (score 182.9, 6 tests: Exact duplicate (same vendor, amount and date) (95); Possible split payment around approval limit (10)).
- Flagged dollars are concentrated: 10 vendors hold 67% of them, led by MUNICIPAL EMPLOYEE PENSION FD ($1.44B).
- 5,652 payments repeat the same vendor, amount and date on a different payment document ($819.0M); most often for HERC RENTALS (812).
- 903 clusters of possible split payments (3,530 payments) sit under the 10,000 approval limit but add up past it.
- Benford first-two-digit test on 219,949 amounts: MAD 0.0023 (Nonconformity). The biggest spike is amounts starting '50' (8,028 more than expected), led by 50.00 paid 5,554 times.
- 138 groups of near-identical vendor names, e.g. "LAKESHORE RECYCLING SYSTEMS" / "LAKESHORE RECYCLING SYSTEM".
- No payments are dated on a weekend or US federal holiday.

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
| Vendor names differing only by case, spacing or punctuation | info | 709 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 7,994 | 40% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |
| Incomplete periods (low monthly volume) | warn | 151,409 | Months with under half the usual volume: 2022-01, 2022-05, 2022-06, 2022-07, 2022-08, 2022-09 .... Best-covered period is 2025-01-01 to 2026-11-30. |

## Exceptions by test

| Test | Exceptions | Vendors | Amount |
|---|---:|---:|---:|
| Exact duplicate (same vendor, amount and date) | 5,652 | 1,042 | $819.0M |
| Large round-number amount | 4,407 | 1,908 | $3.02B |
| Possible split payment around approval limit | 3,530 | 482 | $19.5M |
| Unusually large for this vendor | 1,409 | 381 | $1.22B |
| Just below approval limit | 1,366 | 272 | $13.3M |
| Near duplicate (same vendor and amount within days) | 968 | 409 | $42.3M |
| Similar vendor name (possible duplicate vendor record) | 281 | 281 |  |
| New vendor with large first payment | 220 | 220 | $345.8M |
| Vendor amounts do not follow Benford's Law | 114 | 114 |  |
| Credit with no matching payment | 40 | 21 | $220.7K |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | AT AND T | 182.9 | High | Exact duplicate (same vendor, amount and date) (95); Possible split payment around approval limit (10); Near duplicate (same vendor and amount within days) (10) | $3.2M |
| 2 | SINAI HEALTH SYSTEM | 174.7 | High | Exact duplicate (same vendor, amount and date) (31); Possible split payment around approval limit (6); Near duplicate (same vendor and amount within days) (11) | $2.0M |
| 3 | CHICAGO RECOVERY ALLIANCE | 172.7 | High | Exact duplicate (same vendor, amount and date) (12); Possible split payment around approval limit (12); Unusually large for this vendor (5) | $586.2K |
| 4 | CASEY EQUIPMENT | 170.9 | High | Exact duplicate (same vendor, amount and date) (64); Possible split payment around approval limit (22); Near duplicate (same vendor and amount within days) (16) | $1.2M |
| 5 | NORTHWEST SIDE HOUSING CENTER | 168.6 | High | Exact duplicate (same vendor, amount and date) (36); Possible split payment around approval limit (37); Just below approval limit (11) | $1.9M |
| 6 | CENTER FOR CHANGING LIVES | 166.6 | High | Exact duplicate (same vendor, amount and date) (18); Possible split payment around approval limit (28); Unusually large for this vendor (6) | $300.6K |
| 7 | CHICAGO COMMONS ASSOCIATION 02 | 165.3 | High | Exact duplicate (same vendor, amount and date) (7); Possible split payment around approval limit (10); Near duplicate (same vendor and amount within days) (7) | $265.2K |
| 8 | UNIVERSITY OF CHICAGO 03 | 163.5 | High | Exact duplicate (same vendor, amount and date) (44); Possible split payment around approval limit (34); Near duplicate (same vendor and amount within days) (2) | $464.0K |
| 9 | ACCESS COMMUNITY HEALTH NETWORK | 160.4 | High | Exact duplicate (same vendor, amount and date) (19); Possible split payment around approval limit (12); Near duplicate (same vendor and amount within days) (7) | $161.5K |
| 10 | CHICAGO HOUSE AND SOCIAL SERVICE AGENCY | 159.5 | High | Exact duplicate (same vendor, amount and date) (31); Possible split payment around approval limit (5); Near duplicate (same vendor and amount within days) (7) | $172.5K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 50 | 9,920 | 8,028 | 185.38 | 50.00 (x5554), 500.00 (x2289), 5,000.00 (x279) |
| 15 | 8,771 | 2,606 | 33.66 | 1,550.00 (x1935), 1,500.00 (x1505), 150.00 (x384) |
| 77 | 3,279 | 2,046 | 58.44 | 775.00 (x2273), 773.07 (x16), 7,740.70 (x16) |
| 30 | 4,676 | 1,544 | 27.77 | 300.00 (x1737), 3,000.00 (x260), 30,000.00 (x91) |
| 75 | 2,767 | 1,502 | 42.33 | 750.00 (x1487), 75.00 (x169), 75,000.00 (x102) |

All flags are exceptions for review, not findings of fraud or error.
