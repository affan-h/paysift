# Findings: Kansas City, MO vendor payments 2025

Source: https://data.kcmo.org/Finance/Vendor-Payments-Calendar-Year-2025/u8bc-eqh2

Rows are distribution lines of a payment (one check can pay many vouchers and accounts). The portal describes payment_amount as the check total, but it is the line amount: sum_amount is the check total repeated on every line and adds up to about 17x the city's real spend. Most credit lines are pension-trustee wire netting and contract retainage inside payments that still net positive; these are treated as routine.

## Headline findings

- Analysed 101,799 payments to 5,996 vendors worth $2.09B, 03 Jan 2025 to 31 Dec 2025.
- 17,487 payments (17.18%) worth $600.7M are exceptions for review, across 1,147 vendors; 37 vendors are High priority.
- One source dominates: 11,461 of 17,683 row-level exceptions (65%) are 'Credit with no matching payment' for NORTHERN TRUST. Worth confirming these rows belong in scope before reviewing the rest.
- Top of the review list: LIPPERT MECHANICAL SERVICE (score 143.0, 7 tests: Exact duplicate (same vendor, amount and date) (6); Near duplicate (same vendor and amount within days) (5)).
- Flagged dollars are concentrated: 10 vendors hold 55% of them, led by BLUE CROSS BLUE SHIELD OF KC ($87.4M).
- 476 payments repeat the same vendor, amount and date on a different payment document ($11.2M); most often for ST LOUIS COUNTY SHERIFFS OFFICE (31).
- 211 clusters of possible split payments (1,151 payments) sit under the 10,000 approval limit but add up past it.
- Benford first-two-digit test on 98,232 amounts: MAD 0.0013 (Acceptable conformity). The biggest spike is amounts starting '47' (1,005 more than expected), led by 47.00 paid 1,190 times.
- 22 groups of near-identical vendor names, e.g. "ECONOMIC DEVELOPMENT" / "ECONOMIC DEVELOPMT".
- 479 payments are dated on a weekend or US federal holiday.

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
| Vendor names differing only by case, spacing or punctuation | info | 28 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 606 | 5% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |

## Exceptions by test

| Test | Exceptions | Vendors | Amount |
|---|---:|---:|---:|
| Credit with no matching payment | 13,105 | 24 | $117.9M |
| Possible split payment around approval limit | 1,151 | 142 | $5.2M |
| Large round-number amount | 1,064 | 492 | $288.1M |
| Unusually large for this vendor | 747 | 171 | $153.0M |
| Paid on a weekend or public holiday | 479 | 117 | $5.8M |
| Exact duplicate (same vendor, amount and date) | 476 | 193 | $11.2M |
| Just below approval limit | 253 | 67 | $2.5M |
| Near duplicate (same vendor and amount within days) | 222 | 126 | $3.1M |
| New vendor with large first payment | 186 | 186 | $79.6M |
| Similar vendor name (possible duplicate vendor record) | 47 | 47 |  |
| Vendor amounts do not follow Benford's Law | 36 | 36 |  |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | LIPPERT MECHANICAL SERVICE | 143.0 | High | Exact duplicate (same vendor, amount and date) (6); Near duplicate (same vendor and amount within days) (5); Unusually large for this vendor (1) | $527.0K |
| 2 | DH PACE DBA OVERHEAD DOOR KC | 132.6 | High | Possible split payment around approval limit (6); Exact duplicate (same vendor, amount and date) (2); Just below approval limit (4) | $75.2K |
| 3 | BRENNTAG MID SOUTH | 124.1 | High | Possible split payment around approval limit (19); Unusually large for this vendor (22); Near duplicate (same vendor and amount within days) (3) | $1.1M |
| 4 | CONVERGEONE | 123.5 | High | Exact duplicate (same vendor, amount and date) (24); Near duplicate (same vendor and amount within days) (5); Just below approval limit (4) | $139.8K |
| 5 | GALLS PARENT HOLDINGS | 122.7 | High | Exact duplicate (same vendor, amount and date) (8); Possible split payment around approval limit (3); Unusually large for this vendor (7) | $61.4K |
| 6 | TRUMAN MEDICAL CENTER | 122.1 | High | Unusually large for this vendor (13); Exact duplicate (same vendor, amount and date) (1); Near duplicate (same vendor and amount within days) (1) | $28.6M |
| 7 | CONRAD FIRE EQUIPMENT | 114.8 | High | Possible split payment around approval limit (17); Unusually large for this vendor (8); Near duplicate (same vendor and amount within days) (1) | $7.4M |
| 8 | SCOTWOOD INDUSTRIES | 111.2 | High | Possible split payment around approval limit (361); Near duplicate (same vendor and amount within days) (13); Unusually large for this vendor (3) | $1.1M |
| 9 | SIDDONS MARTIN EMERGENCY GROUP | 110.8 | High | Possible split payment around approval limit (11); Unusually large for this vendor (4); Near duplicate (same vendor and amount within days) (2) | $410.4K |
| 10 | MARK ONE ELECTRIC | 110.5 | High | Unusually large for this vendor (8); Near duplicate (same vendor and amount within days) (2); Just below approval limit (3) | $4.9M |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 47 | 1,903 | 1,005 | 33.67 | 47.00 (x1190), 475.00 (x26), 4,746.00 (x11) |
| 50 | 1,444 | 599 | 20.69 | 50.00 (x363), 5,000.00 (x175), 500.00 (x172) |
| 16 | 3,150 | 564 | 11.22 | 160.00 (x495), 165.00 (x276), 1,600.00 (x120) |
| 30 | 1,938 | 539 | 14.51 | 30.00 (x306), 300.00 (x142), 3,000.00 (x79) |
| 60 | 1,096 | 391 | 14.75 | 60.00 (x374), 600.00 (x58), 6,000.00 (x38) |

All flags are exceptions for review, not findings of fraud or error.
