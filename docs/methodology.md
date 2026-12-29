# Methodology and detailed results

The [README](../README.md) is the short version. This page has every rule, threshold and result.

## From lines to payments

City files list the **lines** of a payment: one check can cover several invoices or accounts. PaySift adds up lines with the same payment number, vendor and date before testing. Without this, three lines on one check look like three payments, and most "split payments" are not splits at all. Chicago's 220,577 lines are 190,647 payments; Kansas City's 101,799 lines are 30,173.

Kansas City numbers the parts of one wire with a letter (`WI5861733A`, `WI5861733B`). The demo loader removes that letter so the parts count as one wire.

## The tests

Every threshold is a field in [`paysift/config.py`](../paysift/config.py).

**Main tests** (2 points, and the payment goes on the review list)

| Test | Rule (defaults) |
|---|---|
| Exact duplicate | Same vendor, amount and date on two different payments |
| Duplicate invoice | Same invoice number on two payments, after cleaning (`INV-0042` = `42`, and `437611-REP` = `437611`), with amounts within 5% of each other |
| Near duplicate | Same vendor and amount within 30 days; 250 or more. Compares whole payments, and each invoice if the file has invoice numbers |
| Look-alike vendor paid | Same amount within 30 days to two vendor records with almost identical names; 1,000 or more |
| Split payment | Each part under the limit, total over it, within 5 days, not under a contract, and very unusual for that vendor (Poisson, under 0.5%) |
| Unusually large | Modified z-score over 3.5 on the log of the amount (Iglewicz & Hoaglin); 10+ payments; 1,000 or more |

**Supporting tests** (1 point, vendor score only)

| Test | Rule (defaults) |
|---|---|
| Just below limit | 2+ payments within 5% under the limit, not under a contract |
| New vendor, large first payment | First payment in the file, not in its first 60 days, and in the top 5% of all payments |
| Round amount | Multiple of 1,000, and 5,000 or more |
| Weekend or holiday | Saturday, Sunday or US federal holiday, unless that day was at least half as busy as a typical day |
| Unmatched credit | No payment of the same amount in the previous 90 days |
| Similar vendor name | 92 out of 100 or more on fuzzy matching (rapidfuzz), with the same digits |

Five rules remove predictable false alarms:

- **Standing prices.** An amount paid to a vendor on 3 or more different days is probably rent or a fixed fee, so the exact, near and look-alike duplicate tests ignore it.
- **Contracts.** Splitting is a way to avoid approval. A payment under a contract was approved through that contract, so the split and just-below-limit tests skip it. In Chicago, 88% of earlier split flags were on contract payments. The cost is that a split hidden inside a contract is missed.
- **Institutions.** Pension funds, banks, insurers and public bodies receive large round payments as routine. Only the duplicate, weekend and name tests apply to them, and their money is reported separately. They are found with a keyword list in [`paysift/vendors.py`](../paysift/vendors.py), which will miss some and catch a few ordinary companies.

- **Catch-all names.** "Miscellaneous Vendor" or "One Time Pay Vendor" stands for many different payees, so comparing its payments means nothing. They stay in the totals but are not tested, and the data quality page shows how many there are. In Richmond, VA's payments file they were 67% of all payments.
- **Cancelled payments.** If the file has a status column, void and cancelled payments are left out. Otherwise a cancelled check and its replacement look like a duplicate.

**How the split test judges "unusual".** It looks at how often the vendor is normally paid, using the vendor's *other* payments, and works out the chance of this many payments landing within 5 days. Only groups with a chance under 0.5% are flagged.

**Benford's Law** describes the whole file and is not a test. A per-vendor version failed 40% of the Chicago vendors it could judge, so it could not tell vendors apart.

## Payments with several signals

Each payment on the review list gets points the same way: 2 per main test, 1 per supporting test. A payment with 3 or more was flagged by at least two tests, and these come first in the app and the Excel report. Some tests overlap (a large round payment can also be unusually large), so two signals are not fully independent.

## Vendor score

```
score = 2 x main tests triggered + 1 x supporting tests triggered
High = 4 or more    Medium = 2 or 3    Low = 0 or 1
```

A test only counts if the vendor is flagged more often than average for its number of payments. A vendor with thousands of payments trips almost every test once, so without this the busiest vendors would always come first. Ties are ordered by the amount to review.

Version 1 used hand-picked weights for each test. A plain count of tests did better on the tuning ledgers, so I dropped the weights.

## What I took from real audit tools

| Source | What it does | What PaySift does |
|---|---|---|
| [Diligent (ACL) payables toolkit](https://help.diligentoneplatform.com/helpdocs/highbond/en-us/Content/marketplace/toolkits/sap_erp_analysis_integration_robot.htm) | Ignores repeated lines inside one invoice; measures outliers from the vendor's median; counts exceptions per vendor | Tests whole payments; median-based outlier test; vendor score is a count of tests |
| [Arizona Auditor General](https://www.azauditor.gov/sites/default/files/2023-11/18-406.pdf) | "The more fields that match between two transactions, the higher the risk"; strip characters from invoice numbers | Payments with several signals come first; invoice numbers are cleaned |
| [NYC Comptroller audit](https://comptroller.nyc.gov/wp-content/uploads/documents/MD02_080A.pdf) | Adds up small purchases from one vendor in a short period and compares them with the limit | Split-payment test |
| [Stripe guide to duplicate payments](https://stripe.com/ae/resources/more/duplicate-payments) | Warns that one supplier under two names can be paid twice unnoticed | Look-alike vendor test |

Commercial tools also check bank accounts, addresses, tax IDs and who approved each payment. Public city data has none of these.

## Accuracy on made-up data

`scripts/validate.py` builds ledgers with planted problems and scores PaySift against them. Full detail: [results/validation.md](../results/validation.md).

To avoid an exam that only asks what the rules already know:

- **Normal data contains look-alikes:** round retainers, identical orders on one day, invoices paid in instalments, weekend call-outs, one-off large purchases.
- **Planted problems don't all fit the rules:** some splits are uneven or spread over 10 days, some repeats differ by a few dollars or come a month later, some invoice numbers are mistyped beyond repair.
- **Tuning and scoring are separate:** the score and the split and duplicate settings were chosen on seeds 1-5. Earlier versions were scored on seeds 101-110 and 201-210, and those were retired once I had seen the results. The numbers below come from new seeds, 301-310: 10 ledgers, 458,645 payments, 3,353 planted problems.

**The review list**

| Payments | Listed | Correct |
|---|---:|---:|
| Flagged by several tests | 1,036 | 80% |
| Flagged by one main test only | 5,156 | 20% |
| Whole list | 6,192 | 30% |

Chicago and Kansas City publish no invoice numbers. Without the invoice test, 78% of payments with several signals were right.

The previous version reported 92% for several tests, on seeds 201-210. On these new seeds that same version gets 82%, so most of the drop is the ledgers and about 2 points are the new rules, which find slightly more problems (71% against 70%). One ledger, seed 310, gets only 49%, because one busy vendor whose normal bills sit just under the limit causes 82 of its 91 false alarms.

**Each test**

| Test | Planted | Flagged | Precision | Recall |
|---|---:|---:|---:|---:|
| Exact duplicate (same vendor, amount and date) | 300 | 589 | 40% | 78% |
| Duplicate invoice number | 700 | 1,014 | 48% | 69% |
| Near duplicate (same vendor and amount within days) | 400 | 452 | 54% | 62% |
| Same amount paid to a look-alike vendor record | 118 | 33 | 88% | 25% |
| Possible split payment around approval limit | 1,040 | 3,290 | 17% | 53% |
| Unusually large for this vendor | 300 | 1,498 | 16% | 78% |
| Just below approval limit | 325 | 2,275 | 8% | 54% |
| New vendor with large first payment | 120 | 136 | 68% | 78% |
| Large round-number amount | 300 | 5,184 | 4% | 67% |
| Paid on a weekend or public holiday | 250 | 1,804 | 14% | 100% |
| Credit with no matching payment | 200 | 450 | 44% | 100% |
| Similar vendor name (possible duplicate vendor record) | 296 | 201 | 95% | 64% |

Precision is the share of flags that were right. Recall is the share of planted problems found. A flag on a problem planted for a *different* test counts as wrong here.

**Vendor ranking.** 32% of vendors had a planted problem. 76% of High vendors did.

| Ranked by | Top 10 | Top 25 | AUC |
|---|---:|---:|---:|
| Number of different tests | 91% | 86% | 0.820 |
| PaySift score | 95% | 85% | 0.812 |
| Version 1 (hand-picked weights) | 83% | 79% | 0.786 |
| Number of flags | 56% | 27% | 0.757 |
| Flagged amount | 55% | 66% | 0.718 |
| Total paid | 26% | 30% | 0.491 |
| Number of payments | 25% | 29% | 0.452 |

The score beats ranking by money or by number of flags. It is about level with simply counting tests, so its main advantage is that busy vendors don't crowd the top of a real list.

**Split payments, one condition at a time**

| Rule | Flagged | False alarms | Precision | Recall |
|---|---:|---:|---:|---:|
| Under the limit each, over it together, within 5 days | 49,579 | 48,651 | 2% | 89% |
| + unusual for this vendor (under 5% likely) | 10,112 | 9,372 | 7% | 71% |
| + very unusual (under 0.5% likely, default) | 3,290 | 2,739 | 17% | 53% |

The made-up ledgers have no contract numbers, so the contract rule is not part of these numbers.

## Checked against real duplicates

When a vendor is paid twice and gives the money back, some cities write that on the credit, for example "DUP PAYMENT INVOICE". I treated each one as a confirmed duplicate and checked whether PaySift had flagged it. Both cities are in the live demo with a tab listing every case. Full detail: [results/real_duplicates.md](../results/real_duplicates.md).

| Corona, CA and Camas, WA | Previous version | This version |
|---|---:|---:|
| Confirmed duplicates found, of 40 with both payments in the file | 12 | 21 |
| Payments flagged as duplicates, of 224,938 | 1,948 | 2,090 |

- **What made the difference:** the near-duplicate test used to compare whole checks. An invoice paid again inside a bigger check, or under a different number (`M26691`, then `M26991`), was invisible. Now each invoice is compared too.
- **This is not an independent score.** I made that change after looking at the misses in these two cities. The rules before it, chosen on Richmond, VA and Fulton County, GA, found 14.
- **A city not used to choose anything:** in Baton Rouge, LA it found 2 of 2, where the previous version found 0. That is too few to prove much. Moreno Valley, CA had no confirmed duplicate with both payments in the file.
- **What it still misses:** duplicates more than 30 days apart, under 250, or for an amount the vendor bills regularly. Catching those would add many more false alarms.
- **What I tried and dropped:** flagging invoice numbers that differ by one digit. On real files that mostly catches ordinary numbered bills, such as `SCAN1901` and `SCAN1903`.
- **What this can't show:** how many of the other flags are wrong. It is also a small sample of duplicates that somebody had already noticed.

## City of Chicago (real data)

Source: [data.cityofchicago.org (s4vu-giwb)](https://data.cityofchicago.org/Administration-Finance/Payments/s4vu-giwb), snapshot of 4 Dec 2026. All results: [findings_chicago.md](../results/findings_chicago.md).

- **The file mixes two kinds of data.** Older contract payments are rolled into summaries, and single payments are only complete from January 2025. PaySift analysed January 2025 to November 2026 and left out 151,409 rows.
- **5,505 of 190,647 payments (2.89%) are on the review list, and 400 have several signals.** For ordinary vendors the list is $457.1M of $11.44B.
- **A good example of a flag that needs a person:** $1,000,000 is recorded for "PEOPLES GAS LIGHT & COKE/COKE FLEET" and again for "PEOPLE'S GAS LIGHTS & COKE COOK FLEET", on the same day. Both have the same voucher number and contract, so it may be one payment listed twice rather than two payments. Only the city's records can settle it.
- **Institutions have another $933.9M on the list.** $651.2M of it is two payments to the Municipal Employee Pension Fund, each matching another payment made to the fund on the same day. The city may simply pay its contribution in equal parts. The data can't settle it.
- **1,893 payments repeat the same vendor, amount and day.** Many could be normal, such as several identical rentals billed at once.
- **Nine of the ten top-ranked vendors look like nonprofits.** One likely reason is that they are repaid under several grants on the same day. That is a pattern to understand first, not evidence against them.
- **A third of the split flags are one book supplier,** Ingram Library Services (443 of 1,289). Vendors who are paid in bursts still fool the split test.
- **No payment is dated on a weekend or holiday.**

## Kansas City, MO 2025 (real data, different structure)

Source: [data.kcmo.org (u8bc-eqh2)](https://data.kcmo.org/Finance/Vendor-Payments-Calendar-Year-2025/u8bc-eqh2). All results: [findings_kansas_city.md](../results/findings_kansas_city.md).

- **The portal describes the two amount columns the wrong way round.** `sum_amount` is the check total repeated on every line. Adding it up gives $35.98B instead of $2.09B. PaySift's quality check warns about the wrong column and passes the right one ([evidence](../results/kansas_city_amount_columns.md)).
- **709 of 30,173 payments (2.35%) are on the review list, and 38 have several signals.** For ordinary vendors that is $41.1M of $1.36B.

## Excel report

Sheets: Summary, Payments to Review, Vendor Ranking, Exceptions, Score Breakdown, Tests Summary, Data Quality, Name Variants, Benford, Methodology. The review sheets have **Reviewer / Status / Review notes** columns, so the workbook can be used as a workpaper.

## AI (Gemini): optional and limited

| Helper | What Gemini receives | What stops a bad answer |
|---|---|---|
| Suggest column matches | Column names, and the *format* of 5 values per column (`Acme 42` becomes `Aaaa 99`) | The column must exist, its values must fit, and the user confirms |
| Suggest next steps in a memo | The names of the tests triggered. No vendor name, no amounts | Each step must start with a checking verb and contain no number or accusing word. Otherwise a standard list is used |

PaySift writes every fact and number in the memo itself. The word checks are simple and can be fooled, so a person should read the memo before using it. A small check on made-up data is in [results/ai_check.md](../results/ai_check.md).

## Applying this to insurance claim payouts

Claim payouts are outgoing payments, so the same steps should apply with a different column mapping. I have not tested this on claims data. The claimant or payee maps to "vendor", the claim number to "invoice", and the adjuster or branch to "department".

| Test | Claims version |
|---|---|
| Duplicate / near duplicate / duplicate invoice | The same claim paid twice, or re-submitted with a re-keyed claim number |
| Split payment / just below limit | Payments kept under an **adjuster's settlement authority**, then repeated |
| New vendor, large first payment | A new payee (repair shop, provider) receiving a large first payout |
| Similar names | Look-alike payees or one provider under several records |
| Round amounts | Estimated settlements rather than invoiced repair costs |
| Weekend / holiday | Payments released outside normal processing |

Fields worth adding for claims: date of loss (payment before loss, or very soon after the policy starts), policy number (several claimants paid to one bank account), and the reserve compared with the payout.

Ranking adjusters or branches instead of vendors would be a natural next step. PaySift does not do that today.

## Limitations

- **False alarms are only measured on made-up data.** The ledgers rest on my assumptions about what normal and problem payments look like.
- **About half of the known real duplicates are still missed.** See the check above for which ones.
- **The approval limit is an assumption.** The cities don't publish one, so 10,000 is a placeholder.
- **Limited fields.** None of the city files have bank details or approver names, and Chicago and Kansas City have no invoice numbers. That rules out the strongest tests, such as two vendors sharing a bank account.
- **"New vendor" means new in the file.**
- **Similar names can be different organisations.** They are listed for review and never merged.

## Design choices

| Choice | Why |
|---|---|
| DuckDB SQL for the tests | Each rule reads as one query an auditor can follow |
| pandas and scipy | Adding up lines, scoring, Benford tables and Poisson probabilities |
| rapidfuzz | Fast comparison of 26,000 vendor names |
| Points, not machine learning | Easy to explain, and there are too few confirmed errors to train on |
| Every demo runs live | Nothing is computed in advance, so what you see is the real work, step by step. Chicago takes the longest |
