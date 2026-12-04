# Findings: Synthetic ledger with planted anomalies

Source: scripts/validate.py (seed 42)

Generated data with known anomalies planted, used to measure each test's precision and recall. See results/validation.md.

## Headline findings

- Analysed 41,870 payments to 526 vendors worth $208.5M, 02 Jan 2024 to 31 Dec 2025.
- 489 payments (1.17%) worth $9.1M are exceptions for review, across 152 vendors; 13 vendors are High priority.
- Top of the review list: ORCHARD STAFFING GROUP (score 144.9, 5 tests: Duplicate invoice number (7); Exact duplicate (same vendor, amount and date) (7)).
- Flagged dollars are concentrated: 10 vendors hold 47% of them, led by GRANITE ANALYTICS PARTNERS ($940.8K).
- 30 payments repeat the same vendor, amount and date on a different payment document ($26.9K); most often for BEACON CATERING (7).
- 59 payments reuse an invoice number already paid to the same vendor ($73.8K).
- 36 clusters of possible split payments (114 payments) sit under the 10,000 approval limit but add up past it.
- Benford first-two-digit test on 41,847 amounts: MAD 0.0007 (Close conformity). The biggest spike is amounts starting '11' (175 more than expected), led by 1,100.99 paid 24 times.
- 12 groups of near-identical vendor names, e.g. "EVERGREEN SUPPLY" / "EVEGREEN SUPPLY".
- 25 payments are dated on a weekend or US federal holiday.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | pass | 0 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 40 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | pass | 0 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Vendor names differing only by case, spacing or punctuation | pass | 0 | Merged automatically by vendor name cleaning. |

## Exceptions by test

| Test | Exceptions | Vendors | Amount |
|---|---:|---:|---:|
| Just below approval limit | 179 | 45 | $1.7M |
| Possible split payment around approval limit | 114 | 31 | $615.3K |
| Unusually large for this vendor | 82 | 45 | $5.4M |
| Duplicate invoice number | 59 | 13 | $73.8K |
| Large round-number amount | 31 | 21 | $890.0K |
| Exact duplicate (same vendor, amount and date) | 30 | 8 | $26.9K |
| Near duplicate (same vendor and amount within days) | 29 | 5 | $46.9K |
| Paid on a weekend or public holiday | 25 | 14 | $23.1K |
| Similar vendor name (possible duplicate vendor record) | 24 | 24 |  |
| Credit with no matching payment | 20 | 20 | $51.9K |
| New vendor with large first payment | 10 | 10 | $1.0M |
| Vendor amounts do not follow Benford's Law | 4 | 4 |  |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | ORCHARD STAFFING GROUP | 144.9 | High | Duplicate invoice number (7); Exact duplicate (same vendor, amount and date) (7); Unusually large for this vendor (1) | $49.5K |
| 2 | REDWOOD TOWING PARTNERS | 131.9 | High | Duplicate invoice number (3); Exact duplicate (same vendor, amount and date) (3); Unusually large for this vendor (2) | $67.1K |
| 3 | HARBOR SECURITY | 128.2 | High | Duplicate invoice number (13); Near duplicate (same vendor and amount within days) (13); Just below approval limit (4) | $62.2K |
| 4 | BEACON CATERING | 117.0 | High | Duplicate invoice number (7); Exact duplicate (same vendor, amount and date) (7); Similar vendor name (possible duplicate vendor record) (1) | $4.5K |
| 5 | EVERGREEN SUPPLY | 113.8 | High | Duplicate invoice number (3); Exact duplicate (same vendor, amount and date) (3); Similar vendor name (possible duplicate vendor record) (1) | $24.4K |
| 6 | PRAIRIE PLUMBING | 112.7 | High | Duplicate invoice number (2); Exact duplicate (same vendor, amount and date) (2); Unusually large for this vendor (1) | $25.6K |
| 7 | SUMMIT LABORATORIES | 108.5 | High | Duplicate invoice number (1); Exact duplicate (same vendor, amount and date) (1); Unusually large for this vendor (2) | $104.9K |
| 8 | NORTHSTAR CATERING GROUP | 104.8 | High | Duplicate invoice number (4); Exact duplicate (same vendor, amount and date) (4); Similar vendor name (possible duplicate vendor record) (1) | $6.3K |
| 9 | BLUEWATER INSURANCE BROKERS GROUP | 97.6 | High | Duplicate invoice number (7); Near duplicate (same vendor and amount within days) (7); Paid on a weekend or public holiday (2) | $12.6K |
| 10 | SUMMIT ELECTRIC | 95.9 | High | Duplicate invoice number (7); Near duplicate (same vendor and amount within days) (7); Paid on a weekend or public holiday (1) | $11.9K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 11 | 1,756 | 175 | 4.46 | 1,100.99 (x24), 110.50 (x24), 11,560.99 (x24) |
| 13 | 1,510 | 163 | 4.51 | 1,320.00 (x24), 1,370.00 (x24), 1,320.50 (x24) |
| 26 | 795 | 109 | 4.18 | 2,630.99 (x24), 2,650.50 (x24), 2,640.00 (x24) |
| 14 | 1,352 | 98 | 2.8 | 1,400.00 (x24), 140.00 (x24), 14,980.50 (x24) |
| 21 | 912 | 67 | 2.29 | 2,180.99 (x24), 2,110.99 (x24), 2,170.50 (x24) |

All flags are exceptions for review, not findings of fraud or error.
