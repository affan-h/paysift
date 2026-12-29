# Findings: Corona, CA (known duplicates)

Source: https://corstat.coronaca.gov/d/mdmf-aswt

Vendor payments with invoice numbers. The city labels some credits as money returned for a duplicate payment, so for those the right answer is known.

## Headline findings

- 5,291 of 202,671 payments (2.61%) are on the review list. 283 of them were flagged by several tests, so start there.
- For ordinary vendors that is $268.5M of $2.24B paid (12.0%). Pension funds, banks and public bodies are counted separately: $1.2M of $794.6M.
- 289 of 17,541 vendors are High priority. Start with LENNAR HOMES OF CA, which triggered 5 of the 12 tests.
- Ten vendors hold 80% of the flagged vendor money, led by CALPERS ($93.1M).
- 152 payments repeat the same vendor, amount and day as another payment, most often for COUNTY OF RIVERSIDE (41).
- 15 groups of payments stay under the $10,000 approval limit but add up past it.
- 169 groups of vendors have almost identical names, such as ARANTINE HILLS HOLDING and ARANTINE HILLS HOLDINGS.

## Data quality

| Check | Status | Rows | Detail |
|---|---|---:|---|
| Unusable rows (missing vendor, amount or date) | pass | 0 | 0 missing vendor, 0 unparseable amounts, 0 unparseable dates. These rows are excluded from the tests. |
| Date format | pass | 0 | Detected format %Y-%m-%d. |
| Future-dated payments | pass | 0 | Payment dates after today usually mean a data entry or extract problem. |
| Implausibly old dates | pass | 0 | Dates before 1990. |
| Zero amounts | info | 300 | Zero-value rows are often voids or placeholders; they are excluded from amount tests. |
| Negative amounts (credits / reversals) | info | 18,568 | Kept and reported by the credits test. |
| Exact duplicate rows in the file | warn | 43,578 | Rows identical in every original column. Could be a double posting or an extract issue. |
| Payments under a catch-all vendor name | pass | 0 | Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. Ask for the real payee names. |
| Vendor names differing only by case, spacing or punctuation | info | 134 | Merged automatically by vendor name cleaning. |
| Amount repeated on every line of a payment | pass | 1,656 | 4% of multi-line payment IDs repeat one amount on every line. If high, the mapped amount may be a header total and summing it would double count. |

## Flags by test

| Test | Type | Flags | Vendors | Amount |
|---|---|---:|---:|---:|
| Unusually large for this vendor | main | 3,657 | 533 | $252.1M |
| Near duplicate (same vendor and amount within days) | main | 1,238 | 536 | $10.6M |
| Duplicate invoice number | main | 790 | 405 | $12.7M |
| Exact duplicate (same vendor, amount and date) | main | 152 | 67 | $1.3M |
| Possible split payment around approval limit | main | 44 | 14 | $254.4K |
| Same amount paid to a look-alike vendor record | main | 6 | 3 | $47.2K |
| Large round-number amount | supporting | 1,121 | 463 | $70.2M |
| Just below approval limit | supporting | 508 | 143 | $5.0M |
| New vendor with large first payment | supporting | 362 | 362 | $74.8M |
| Similar vendor name (possible duplicate vendor record) | supporting | 343 | 343 |  |
| Credit with no matching payment | supporting | 331 | 253 | $247.3K |
| Paid on a weekend or public holiday | supporting | 52 | 6 | $20.1M |

## Top 10 vendors to review

| Rank | Vendor | Score | Priority | Main reasons | Flagged |
|---:|---|---:|---|---|---:|
| 1 | LENNAR HOMES OF CA | 9 | High | Unusually large for this vendor (12); Possible split payment around approval limit (5); Exact duplicate (same vendor, amount and date) (1) | $799.3K |
| 2 | ALLIANT INSURANCE SERVICES | 8 | High | Unusually large for this vendor (5); Duplicate invoice number (4); Exact duplicate (same vendor, amount and date) (2) | $5.9M |
| 3 | LEAGUE OF CALIFORNIA CITIES | 8 | High | Unusually large for this vendor (11); Exact duplicate (same vendor, amount and date) (1); Duplicate invoice number (1) | $397.0K |
| 4 | SARE REGIS GROUP | 8 | High | Same amount paid to a look-alike vendor record (4); Exact duplicate (same vendor, amount and date) (2); Duplicate invoice number (2) | $50.0K |
| 5 | T MOBILE | 8 | High | Duplicate invoice number (5); Exact duplicate (same vendor, amount and date) (3); Near duplicate (same vendor and amount within days) (3) | $34.0K |
| 6 | SOUTH COAST AIR QUALITY MGMNT DISTRICT | 8 | High | Duplicate invoice number (27); Exact duplicate (same vendor, amount and date) (11); Near duplicate (same vendor and amount within days) (9) | $33.0K |
| 7 | SEVENTY TWO HOUR | 7 | High | Near duplicate (same vendor and amount within days) (4); Unusually large for this vendor (2); Exact duplicate (same vendor, amount and date) (1) | $505.8K |
| 8 | DENNIS PHINNEY ENGINEERING | 7 | High | Unusually large for this vendor (2); Near duplicate (same vendor and amount within days) (1); Large round-number amount (5) | $86.6K |
| 9 | ULTRA WELDING | 7 | High | Near duplicate (same vendor and amount within days) (5); Duplicate invoice number (2); Unusually large for this vendor (2) | $25.7K |
| 10 | ARANTINE HILLS HOLDING | 7 | High | Duplicate invoice number (1); Same amount paid to a look-alike vendor record (1); Large round-number amount (2) | $13.7K |

## Benford: most over-represented first two digits

| Digits | Count | Excess vs Benford | z | Most common amounts |
|---:|---:|---:|---:|---|
| 50 | 4,389 | 2,661 | 64.27 | 50.00 (x1928), 505.96 (x554), 500.00 (x404) |
| 18 | 7,136 | 2,417 | 35.6 | 185.08 (x458), 181.48 (x438), 187.74 (x414) |
| 17 | 6,804 | 1,816 | 26.02 | 172.23 (x366), 172.48 (x361), 1,722.43 (x243) |
| 14 | 7,693 | 1,672 | 21.87 | 1,498.44 (x280), 1,448.13 (x270), 1,430.80 (x266) |
| 20 | 5,821 | 1,563 | 24.2 | 200.00 (x850), 2,000.00 (x556), 200.43 (x441) |

All flags are exceptions for review, not findings of fraud or error.
