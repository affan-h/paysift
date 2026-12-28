# Findings: Synthetic ledger with planted problems

Source: scripts/validate.py (seed 201)

Made-up data with known problems planted in it, used to measure accuracy. See results/validation.md.

## Headline findings

- 643 of 45,552 payments (1.41%) are on the review list. 90 of them were flagged by several tests, so start there.
- For ordinary vendors that is $7.4M of $172.4M paid (4.3%). Pension funds, banks and public bodies are counted separately: $0.00 of $0.00.
- 71 of 543 vendors are High priority. Start with STERLING BUILDERS, which triggered 7 of the 12 tests.
- Ten vendors hold 45% of the flagged vendor money, led by EVERGREEN ROOFING ($798.7K).
- 47 payments repeat the same vendor, amount and day as another payment, most often for LIBERTY LABORATORIES (2).
- 77 groups of payments stay under the $10,000 approval limit but add up past it.
- 11 groups of vendors have almost identical names, such as IRONWOOD INSURANCE BROKERS and IRONWOOD INSURANCE BROK.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | pass | 0 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 89 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 2 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Vendor names differing only by case, spacing or punctuation | info | 1 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 0 | 0% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Possible split payment around approval limit | main | 393 | 36 | $2.1M |
| Unusually large for this vendor | main | 127 | 83 | $4.9M |
| Duplicate invoice number | main | 98 | 80 | $325.0K |
| Exact duplicate (same vendor, amount and date) | main | 47 | 43 | $224.1K |
| Near duplicate (same vendor and amount within days) | main | 27 | 24 | $148.8K |
| Same amount paid to a look-alike vendor record | main | 4 | 4 | $15.0K |
| Large round-number amount | supporting | 441 | 40 | $5.4M |
| Just below approval limit | supporting | 189 | 53 | $1.8M |
| Paid on a weekend or public holiday | supporting | 144 | 30 | $460.9K |
| Credit with no matching payment | supporting | 50 | 43 | $85.0K |
| Similar vendor name (possible duplicate vendor record) | supporting | 22 | 22 |  |
| New vendor with large first payment | supporting | 18 | 18 | $577.0K |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | STERLING BUILDERS | 11 | High | Exact duplicate (same vendor, amount and date) (2); Duplicate invoice number (2); Possible split payment around approval limit (2) | $108.7K |
| 2 | LAKESHORE ROOFING | 9 | High | Possible split payment around approval limit (80); Duplicate invoice number (2); Near duplicate (same vendor and amount within days) (2) | $642.2K |
| 3 | REDWOOD INSURANCE BROKERS | 8 | High | Possible split payment around approval limit (5); Unusually large for this vendor (1); Large round-number amount (19) | $270.1K |
| 4 | KEYSTONE LANDSCAPING | 8 | High | Possible split payment around approval limit (4); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $62.8K |
| 5 | RIVERSIDE LABORATORIES PARTNERS | 8 | High | Duplicate invoice number (3); Near duplicate (same vendor and amount within days) (2); Unusually large for this vendor (1) | $40.2K |
| 6 | PATRIOT ROOFING | 7 | High | Possible split payment around approval limit (23); Duplicate invoice number (1); Near duplicate (same vendor and amount within days) (1) | $145.0K |
| 7 | IRONWOOD INSURANCE BROKERS | 7 | High | Possible split payment around approval limit (7); Exact duplicate (same vendor, amount and date) (1); Unusually large for this vendor (1) | $100.0K |
| 8 | QUANTUM LEGAL SERVICES | 7 | High | Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1); Unusually large for this vendor (1) | $80.6K |
| 9 | ORCHARD STAFFING | 7 | High | Possible split payment around approval limit (4); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $21.3K |
| 10 | REDWOOD LABORATORIES | 6 | High | Possible split payment around approval limit (56); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $312.0K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 11 | 1,873 | 152 | 3.73 | 1,186.47 (x23), 11,000.00 (x23), 1,176.33 (x23) |
| 80 | 355 | 109 | 6.96 | 8,000.00 (x72), 801.96 (x6), 80.11 (x3) |
| 12 | 1,679 | 96 | 2.45 | 12,000.00 (x48), 1,219.14 (x13), 1,266.15 (x9) |
| 74 | 332 | 67 | 4.07 | 7,441.04 (x23), 748.56 (x23), 749.81 (x12) |
| 96 | 267 | 62 | 4.31 | 969.49 (x24), 965.88 (x23), 96.42 (x8) |

All flags are exceptions for review, not findings of fraud or error.
