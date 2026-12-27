# Methodology and detailed results

The [README](../README.md) is the short version. This page has every rule, threshold and result.

## The tests

| Test | Why it matters | Rule (defaults) |
|---|---|---|
| Exact duplicate | The most common way money is paid twice | Same vendor, amount and date on different payment documents |
| Duplicate invoice | One invoice should be paid once | Invoice numbers normalised (`INV-0042` = `42`) |
| Near duplicate | Re-submitted invoices a few days apart | Same vendor + amount within 14 days; ≥ 1,000; amounts paid 4+ times are treated as recurring |
| Split payment | Splitting purchases avoids approval | Parts under the limit, sum over it, within 3 days, similar sizes, unusual for that vendor (Poisson) |
| Just below limit | Amounts chosen to dodge review | 2+ payments within 5% under the limit |
| Unusually large | Far above the vendor's norm | Modified z-score > 3.5 on log amount (Iglewicz & Hoaglin) |
| New vendor, large first payment | No history to compare | First payment in top 5% of all payments |
| Benford (per vendor) | Invented amounts rarely follow Benford | 50+ payments spanning two orders of magnitude; MAD > 0.015 **and** above what chance gives for that sample size (Monte Carlo) |
| Similar vendor name | Duplicate vendor master records | rapidfuzz token-sort ≥ 92, same digits, not just a different middle initial |
| Round amount | Real invoices are rarely round | Multiple of 1,000 and ≥ 5,000 |
| Weekend / holiday | Outside normal processing | Saturday, Sunday or US federal holiday |
| Unmatched credit | Misapplied refunds, double credit memos | No matching payment in 90 days and the payment does not net positive |

Overall Benford conformity uses the first-two-digit test with Nigrini's MAD cut-offs. PaySift then lists the specific amounts behind each spike, so "the file fails Benford" becomes "here is what to look at".

## Risk score: deliberately simple

```
test points  = weight × (1 + min(1, log10(hits)))      1 hit = weight, 10+ hits = 2 × weight
materiality  = up to 20 points by flagged dollars (percentile among flagged vendors)
risk score   = Σ test points + materiality             High ≥ 75 · Medium ≥ 40 · Low
```

Strong evidence (duplicate invoice 30, duplicates 25, splits 20) outweighs weak signals (round amounts 5, weekends 5). Repeat hits count, with diminishing returns. Every score breaks down line by line in the app and the workbook. I chose a points table over a machine-learning model because an auditor has to be able to defend why a vendor is on the list, and there are no labelled outcomes to train on.

## Excel workbook for auditors

Sheets:
- **Summary**
- **Vendor Ranking**
- **Exceptions**, joined to the payment details
- **Score Breakdown**
- **Tests Summary**
- **Data Quality**
- **Name Variants**
- **Benford**, with a native Excel chart
- **Methodology**

Review sheets have **Reviewer / Status / Review notes** columns with a status dropdown (Not started → In review → Explained → Escalated → Closed), filters, frozen headers and priority colouring. The workbook can serve as a workpaper.

## AI (Gemini): small, bounded and optional

1. **Column mapping help:** when the rule-based mapper is not confident (headers like `Bnf`, `Amt_net`, `PstDt`), Gemini suggests a mapping from the column names and 5 sample rows. Suggestions are validated (the column must exist and its values must fit the field) and the user confirms them.
2. **Vendor review memo:** Gemini rewrites PaySift's *computed* facts for one vendor into a short memo with observations and suggested audit steps. A **grounding check** rejects any draft that contains a number not present in those facts, or that uses words like "fraud". The template memo is used instead.

Without a key, or if the API fails, the app falls back to rule-based mapping and a template memo. Everything else works the same.

Every threshold is a field in [`paysift/config.py`](../paysift/config.py).

## Results

Scripts in this repo generate every number below. Nothing is typed in by hand.

### 1. Validation on planted anomalies (synthetic data)

`scripts/validate.py` generates a realistic 24-month ledger with a fixed seed: 41,870 payments to 526 vendors, including recurring charges, weekday-only processing and sequential invoice numbers. It then plants **254 anomalous payments on 66 vendors** and scores every test against them.

| Test | Planted | Flagged | Precision | Recall |
|---|---:|---:|---:|---:|
| Exact duplicate | 30 | 30 | 100% | 100% |
| Duplicate invoice number (re-keyed, e.g. `ABC-01234` vs `abc 1234`) | 59 | 59 | 100% | 100% |
| Near duplicate (same amount within 14 days) | 29 | 29 | 100% | 100% |
| Split payment around the approval limit | 60 | 114 | 22% | 42% |
| Repeated amounts just below the limit | 25 | 179 | 13% | 96% |
| Unusually large for this vendor | 25 | 82 | 26% | 84% |
| New vendor with large first payment | 10 | 10 | 100% | 100% |
| Large round-number amount | 30 | 31 | 97% | 100% |
| Weekend / public holiday | 25 | 25 | 100% | 100% |
| Credit with no matching payment | 20 | 20 | 100% | 100% |
| Vendor fails Benford's Law | 4 | 4 | 100% | 100% |
| Similar vendor name (duplicate vendor record) | 24 | 24 | 100% | 100% |

**Vendor ranking:** 100% of the top 10 vendors and 80% of the top 25 had planted anomalies. ROC AUC is **0.916**, and all 13 "High" priority vendors were planted ones.

**The honest part:** split payments are the hardest test. 27% of payments fall in the range where a split part would sit, so two payments that happen to add up past the limit are common by chance. The report shows how each rule condition trades recall for precision:

| Split rule | Flagged | Precision | Recall |
|---|---:|---:|---:|
| Each part under the limit, sum over it (7 days) | 5,153 | 1% | 100% |
| + window 3 days | 3,259 | 2% | 85% |
| + similar part sizes (largest / smallest ≤ 1.5) | 1,425 | 3% | 68% |
| + unusual for this vendor (Poisson p < 0.05) **[default]** | 114 | 22% | 42% |
| stricter: Poisson p < 0.01 | 25 | 68% | 28% |

The outlier test's precision counts 32 flags on rows planted for *other* tests (a large round amount is also an outlier) as false positives. Full detail: [results/validation.md](../results/validation.md).

### 2. City of Chicago vendor payments (real data)

Source: [data.cityofchicago.org (s4vu-giwb)](https://data.cityofchicago.org/Administration-Finance/Payments/s4vu-giwb). Snapshot taken 4 Dec 2026.

- **The data quality step found that the file mixes two kinds of data.** Older records are rolled up per vendor and contract, and only rows with a full date are individual payments. Even those are only complete from January 2025, so PaySift analysed **220,577 payments worth $20.44B** (Jan 2025 to Nov 2026) and left out 151,409 rows from thin months, with the reason stated.
- **16,153 payments (7.32%) worth $4.60B** are exceptions for review, across 3,617 vendors. **377 vendors** are High priority.
- **5,652 payments repeat the same vendor, amount and date on a different payment document ($819.0M).** Herc Rentals has the most (812).
- **The amounts as a whole do not follow Benford's Law** (first-two-digit MAD 0.0023, Nigrini "nonconformity"). The biggest spike is amounts starting "50", driven by **$50.00 paid 5,554 times**, a fixed-fee pattern. This is the textbook reason a Benford flag is a prompt to investigate, not a verdict.
- **138 groups of near-identical vendor names**, e.g. "LAKESHORE RECYCLING SYSTEMS" / "LAKESHORE RECYCLING SYSTEM" and "SECRETARY OF STATE" / "SECRETERY OF STATE".
- No payments are dated on a weekend or holiday. Chicago's check dates are all business days.

### 3. Kansas City, MO vendor payments 2025 (real data, different structure)

Source: [data.kcmo.org (u8bc-eqh2)](https://data.kcmo.org/Finance/Vendor-Payments-Calendar-Year-2025/u8bc-eqh2). This is a second dataset with different columns (check number, payment method, fund, account), used to show that PaySift generalises.

- **The portal's description has the two amount columns the wrong way round.** It calls `payment_amount` the check total. In the data, `payment_amount` is the line amount, and `sum_amount` is the check total repeated on every line: summing it gives **$35.98B instead of $2.09B (17.2× too high)**. PaySift's "amount repeated on every line" check passes the correct column and **warns on the wrong one** ([evidence](../results/kansas_city_amount_columns.md)).
- **One source dominates the exceptions:** 11,461 of 17,683 row-level exceptions (65%) are negative pension-trust lines for Northern Trust. PaySift reports this so the auditor can confirm whether those rows belong in scope before reviewing the rest.
- 476 same-day duplicate payments on different checks ($11.2M), 211 split-payment clusters and 479 weekend or holiday payments.

## Applying this to insurance claim payouts

Claim payouts are outgoing payments, so the same pipeline applies with a different column mapping. The claimant or payee maps to "vendor", the claim number to "invoice", and the adjuster or branch to "department".

| Test | Claims version |
|---|---|
| Duplicate / near duplicate / duplicate invoice | The same claim paid twice, or re-submitted with a re-keyed claim number |
| Split payment / just below limit | Payments kept under an **adjuster's settlement authority**, then repeated |
| New vendor, large first payment | A new payee (repair shop, provider) receiving a large first payout |
| Similar names | Look-alike payees or one provider under several records |
| Round amounts | Estimated settlements rather than invoiced repair costs |
| Benford per payee | Claim amounts that look invented |
| Weekend / holiday | Payments released outside normal processing |
| Score by department | Rank adjusters or branches instead of vendors to target reviews |

Fields worth adding for claims: date of loss (payment before loss, or very soon after the policy starts), policy number (several claimants paid to one bank account), and the reserve compared with the payout.

## Limitations

- **Approval limit is an assumption.** The public datasets do not publish one, so 10,000 is a placeholder that you can change in the app.
- **No ground truth on real data.** The real-data numbers are exceptions for review, not confirmed errors. Accuracy is measured only on synthetic data, which has its own assumptions (e.g. planted splits have similar part sizes).
- **Limited fields:** no invoice numbers, bank details or approver IDs in the public data. That rules out the strongest tests (same bank account for different vendors, segregation of duties).
- **Split and just-below tests are noisy by nature,** so they carry modest weights and their trade-offs are published above.
- **"New vendor" means new in the file.** Vendors first seen soon after the data starts are excluded (a 60-day grace period).
- **Fuzzy name matching** finds look-alikes, some of which are different organisations (e.g. Northern vs Northeastern Illinois University). That is why variants are listed for review, never merged.
- **Weekend and holiday rules use the US federal calendar.**

## Design choices

| Choice | Why |
|---|---|
| **DuckDB SQL for the tests** | Each rule reads as a query an auditor can follow (window functions, self-joins, anti-joins), and all ten row-level tests run on 220k Chicago payments in about 1.5 seconds |
| **pandas + scipy** for statistics | Benford tables, modified z-scores, Poisson tail probabilities and Monte Carlo limits |
| **rapidfuzz** for names | Fast fuzzy matching with blocking, so 26k Chicago vendor names are compared in about 9 seconds |
| **Points table, not ML** | Explainable to an auditor; no labelled outcomes exist to train on |
| **Streamlit** | One free deploy and one link for the demo; the engine is a plain Python package, so the same code powers the FastAPI service |
| **Pydantic** | One typed config object holds every threshold, and the AI answers are schema-validated |
| **Precomputed demo results** | The demo opens instantly; changing a setting re-runs the full pipeline live |
