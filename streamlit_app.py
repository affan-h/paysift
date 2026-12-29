"""PaySift web app.   Run with: streamlit run streamlit_app.py

The sidebar has three pages:
    Review payments      pick a dataset and run the tests, then: overview, vendors to review, payments to review
                         (and known duplicates, for the two cities that label them)
    How accurate is it?  results on real confirmed duplicates and on made-up ledgers
    Upload your file     run PaySift on your own payments

The analysis itself lives in the paysift/ package. This file only shows it.
Colours and charts are in app_style.py.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

from app_style import (
    benford_chart,
    card,
    months_chart,
    payments_chart,
    score_chart,
    tests_chart,
    text,
    top_vendors_chart,
)
from paysift import AnalysisConfig, run_analysis
from paysift.ai import draft_memo, get_api_key, suggest_mapping_ai
from paysift.checks import TEST_LABELS, TEST_SHORT
from paysift.config import FIELD_DESCRIPTIONS, MAIN_TESTS, REQUIRED_FIELDS, SEVERAL_SIGNALS, STANDARD_FIELDS
from paysift.demo import DATASETS, load_raw
from paysift.export import build_workbook, methodology_frame
from paysift.files import read_table
from paysift.insights import headline_findings, money, plain_reasons, test_summary
from paysift.known import compare_with_labels
from paysift.mapping import suggest_mapping
from paysift.pipeline import AnalysisResult
from paysift.scoring import review_list

ROOT = Path(__file__).resolve().parent
REVIEW, ACCURACY, UPLOAD = PAGES = ["Review payments", "How accurate is it?", "Upload your file"]
TABS = ["Overview", "Vendors to review", "Payments to review"]
DOLLARS = st.column_config.NumberColumn(format="dollar")
KEEP_RUNS = 3
AI_LIMIT = 10  # Gemini requests per visit, so one visitor cannot use up a shared key


# ------------------------------------------------------------------ getting a result


@st.cache_resource(show_spinner="Opening the file...", max_entries=2)
def open_file(key: str) -> pd.DataFrame:
    return load_raw(key)


@dataclass
class Run:
    """One finished analysis, kept for this visit."""

    result: AnalysisResult
    log: list[str]
    seconds: float
    known: pd.DataFrame | None  # confirmed duplicates, for the cities that label them


def run_live(key: str, raw: pd.DataFrame, mapping: dict, config: AnalysisConfig, restrict: bool) -> None:
    """Run the analysis now and show each step as it finishes. Nothing is computed in advance."""
    start, log = time.perf_counter(), []
    with st.status("Starting...", expanded=True) as status:
        def step(doing: str, result: str | None = None) -> None:
            if result is None:
                status.update(label=f"{doing}...", expanded=True)
            else:
                log.append(f"{doing}: **{result}**")
                st.markdown(text(f"✓ {log[-1]}"))

        result, known = run_analysis(raw, mapping, config, restrict_to_coverage=restrict, step=step), None
        if key in DATASETS and DATASETS[key].known_duplicates:
            step("Compare with the city's own labels")
            known = compare_with_labels(result, raw, mapping)
            found, missed = ((known["result"] == r).sum() for r in ("Found", "Missed"))
            step("Compare with the city's own labels", f"{found} of {found + missed} confirmed duplicates found")
    runs = st.session_state.setdefault("runs", {})
    runs.pop(key, None)
    runs[key] = Run(result, log, time.perf_counter() - start, known)
    while len(runs) > KEEP_RUNS:  # results are large, so only the latest are kept
        runs.pop(next(iter(runs)))


def ai_allowed() -> bool:
    """Count this Gemini request. False once the visit's limit is reached."""
    st.session_state["ai_used"] = st.session_state.get("ai_used", 0) + 1
    return st.session_state["ai_used"] <= AI_LIMIT


# ------------------------------------------------------------------ sidebar


def sidebar() -> tuple[str, str, AnalysisConfig, str | None]:
    """Page, dataset and settings. Returns (page, dataset, config, Gemini key)."""
    # Streamlit forgets a widget that is not on the page, so keep the choices when switching pages
    for name in ("dataset", *(f"set_{f}" for f in AnalysisConfig.model_fields), "gemini_key"):
        if name in st.session_state:
            st.session_state[name] = st.session_state[name]
    st.logo(ROOT / "docs" / "images" / "logo.svg", size="large")
    names = {key: ds.title for key, ds in DATASETS.items()}
    if "upload" in st.session_state:
        names["upload"] = f"Your file: {st.session_state['upload']['name']}"
    with st.sidebar:
        page = st.radio("Page", PAGES, key="page")
        dataset = st.session_state.get("dataset", next(iter(names)))
        if page == REVIEW:
            dataset = st.radio("Dataset", list(names), format_func=names.get, key="dataset")
        if page == ACCURACY:  # these results are fixed, so there is nothing to set
            return page, dataset, AnalysisConfig(), None
        with st.expander("Settings"):
            d = AnalysisConfig()
            config = AnalysisConfig(
                approval_threshold=st.number_input(
                    "Approval limit ($)", 100.0, 1e9, d.approval_threshold, step=500.0, key="set_approval_threshold",
                    help="Payments above this need sign-off. The public datasets do not state one, "
                         "so 10,000 is an assumption."),
                materiality=st.number_input(
                    "Ignore small amounts below ($)", 0.0, 1e9, d.materiality, step=100.0, key="set_materiality",
                    help="Applies to look-alike vendor payments and unusually large payments."),
                near_duplicate_min=st.number_input(
                    "Ignore near duplicates below ($)", 0.0, 1e9, d.near_duplicate_min, step=50.0,
                    key="set_near_duplicate_min"),
                near_duplicate_days=st.slider("Near-duplicate window (days)", 1, 60, d.near_duplicate_days,
                                              key="set_near_duplicate_days"),
                split_window_days=st.slider("Split-payment window (days)", 0, 14, d.split_window_days,
                                            key="set_split_window_days"),
            )
            try:
                saved_key = st.secrets.get("GEMINI_API_KEY")
            except FileNotFoundError:  # no secrets file: the AI helpers are optional
                saved_key = None
            typed_key = st.text_input("Gemini API key (optional)", type="password", key="gemini_key",
                                      help="Only used to suggest next steps in the memo and to help match columns. "
                                           "No payment data is sent. The key is not stored.")
        st.caption("A flag is a reason to look, never a finding of fraud.")
    return page, dataset, config, get_api_key(typed_key or saved_key)


# ------------------------------------------------------------------ tab 1: overview


def overview(result) -> None:
    s = result.summary
    vendor_flagged = s["amount_flagged"] - s["amount_flagged_institutions"]
    st.markdown(text(f"#### {s['payments_flagged']:,} of {s['payments_analysed']:,} payments need a second look. "
                     f"Start with the {s['payments_several_signals']:,} that several tests flagged."))
    c = st.columns(4)
    card(c[0], "Total paid", money(s["total_paid"]), f"{s['start']:%b %Y} to {s['end']:%b %Y}")
    card(c[1], "Payments to review", f"{s['payments_flagged']:,}", f"{s['pct_payments_flagged']}% of payments")
    card(c[2], "Amount to review", money(vendor_flagged),
         f"+ {money(s['amount_flagged_institutions'])} institutions",
         help="Money paid to ordinary vendors. "
              "Institutions are pension funds, banks, insurers and public bodies. Large round payments to them are "
              "routine, so they are kept out of the main figure.")
    card(c[3], "High priority", f"{s['high_priority_vendors']:,}", "vendors to review first")

    summary = test_summary(result)
    if summary.empty:
        st.success("Nothing was flagged: every test passed on this data.")
    else:
        findings = headline_findings(result)[2:]  # the first two repeat the numbers above
        st.subheader("What stands out")
        for finding in findings[:3]:
            st.markdown(text(f"- {finding}"))
        left, right = st.columns(2)
        with left:
            tests_chart(summary)
        with right:
            top_vendors_chart(result.vendor_ranking)
        st.caption("Main tests (blue) put a payment on the review list. Supporting tests (grey) are weak on their own, "
                   "so they only add context to a vendor's score.")
        if findings[3:]:
            with st.expander("More findings"):
                for finding in findings[3:]:
                    st.markdown(text(f"- {finding}"))

    st.subheader("More detail")
    with st.expander("Data quality: can this file be trusted?"):
        st.write("These checks run before any test. Unusable rows and incomplete months are left out.")
        icons = {"pass": "✅ pass", "info": "ℹ️ info", "warn": "⚠️ warn", "fail": "⛔ fail"}
        st.dataframe(result.data_quality.assign(status=result.data_quality["status"].map(icons)), hide_index=True,
                     column_config={"detail": st.column_config.TextColumn(width="large")})
        if not result.monthly_rows.empty:
            months_chart(result.monthly_rows)
    with st.expander("Benford's Law: do the amounts look natural?"):
        st.write("In naturally occurring amounts, low first digits are more common than high ones. "
                 "A spike above the orange line shows an amount that repeats more than expected, often a fixed fee. "
                 "This describes the file. It does not affect any vendor's score.")
        if not result.benford_digits.empty:
            benford_chart(result.benford_digits)
            st.caption(f"Average gap from the expected line (MAD): {result.benford_mad:.4f}, "
                       f"rated '{result.benford_conformity}'.")
        if not result.benford_spikes.empty:
            st.dataframe(result.benford_spikes, hide_index=True)
    with st.expander("Similar vendor names: is one vendor recorded twice?"):
        st.write("Two records for one vendor can hide duplicate payments. "
                 "These are listed for review and never merged automatically.")
        st.dataframe(result.name_variants, hide_index=True, column_config={"total": DOLLARS})


# ------------------------------------------------------------------ tab 2: vendors to review


def vendors(result, api_key: str | None) -> None:
    ranking = result.vendor_ranking
    if ranking.empty:
        st.success("No vendor was flagged.")
        return
    st.write("Vendors are ranked by risk score: 2 points for each main test they trigger more often than average, "
             "1 for each supporting test. Ties are ordered by the amount to review.")
    c1, c2 = st.columns(2)
    priorities = c1.multiselect("Priority", ["High", "Medium", "Low"], ["High"])
    search = c2.text_input("Search vendor name")
    view = ranking[ranking["priority"].isin(priorities)] if priorities else ranking
    view = view[view["vendor"].str.contains(search.upper(), regex=False)]
    st.dataframe(
        view[["rank", "vendor", "risk_score", "priority", "flagged_payments", "flagged_amount"]],
        hide_index=True, height=300,
        column_config={
            "risk_score": st.column_config.ProgressColumn("risk score", format="%.0f", min_value=0,
                                                          max_value=float(ranking["risk_score"].max())),
            "flagged_payments": "payments to review",
            "flagged_amount": st.column_config.NumberColumn("amount to review", format="dollar"),
        },
    )
    if view.empty:
        st.info("No vendor matches these filters.")
    else:
        one_vendor(result, st.selectbox("Choose a vendor to look at", view["vendor"].head(500)), api_key)



# ------------------------------------------------------------------ tab 3: payments to review


@st.cache_data(show_spinner=False, max_entries=6)
def payment_list(exceptions: pd.DataFrame) -> pd.DataFrame:
    return review_list(exceptions)


def payments(result) -> None:
    listed = payment_list(result.exceptions)
    if listed.empty:
        st.success("No payment is on the review list.")
        return
    several = int((listed["points"] >= SEVERAL_SIGNALS).sum())
    st.write(f"On test data, payments flagged by several tests were far more often real problems, so they "
             f"come first: "
             f"**{several:,} of {len(listed):,}** here. Each main test is 2 points and each supporting test is 1.")
    only_several = st.toggle("Only payments with several signals", several > 0)
    picked = st.multiselect("Test", [TEST_SHORT[t] for t in MAIN_TESTS])
    view = listed[listed["points"] >= SEVERAL_SIGNALS] if only_several else listed
    if picked:
        view = view[view["tests"].map(lambda tests: any(p in tests for p in picked))]
    st.caption(f"{len(view):,} payments. The table shows up to 5,000; the download has them all.")
    st.dataframe(view.head(5000)[["points", "vendor", "date", "amount", "tests", "why"]], hide_index=True, height=560,
                 column_config={"amount": DOLLARS, "date": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                "why": st.column_config.TextColumn("why it was flagged", width="large")})
    st.download_button("Download as CSV", view.to_csv(index=False), "payments_to_review.csv")


# ------------------------------------------------------------------ one vendor (used in tab 2)


def one_vendor(result, vendor: str, api_key: str | None) -> None:
    row = result.vendor_ranking.set_index("vendor").loc[vendor]
    flags = result.exceptions[result.exceptions["vendor"] == vendor]
    st.subheader(vendor)
    c = st.columns(3)
    card(c[0], "Risk score", f"{row['risk_score']:.0f}", f"{row['priority']} priority, rank {row['rank']:,}")
    card(c[1], "Amount to review", money(row["flagged_amount"]), f"{int(row['flagged_payments']):,} payments")
    card(c[2], "Total paid", money(row["total_paid"]), f"{int(row['payments']):,} payments")

    st.markdown("**Why it was flagged**")
    for reason in plain_reasons(result, vendor):
        st.markdown(text(f"- {reason}"))

    tests_per_row = (flags.dropna(subset=["row_id"]).assign(label=lambda d: d["test"].map(TEST_LABELS))
                     .groupby("row_id")["label"].apply(lambda s: "<br>".join(sorted(set(s)))))
    payments = result.payments[result.payments["vendor"] == vendor]
    left, right = st.columns(2)
    with left:
        payments_chart(payments.assign(flags=payments["row_id"].map(tests_per_row)))
    with right:
        breakdown = result.score_breakdown
        score_chart(breakdown[breakdown["vendor"] == vendor])
        st.caption("A test adds 0 when the vendor is flagged no more often than average for its number of payments.")

    with st.expander("Flagged payments for this vendor"):
        exceptions_table(flags.assign(test=flags["test"].map(TEST_LABELS)).sort_values(["test", "date"]))
    with st.expander("Review memo"):
        st.write("A short write-up for the audit file. PaySift writes the facts. Gemini, if a key is set, only suggests "
                 "what to check next: it is sent the names of the tests triggered, not the vendor or any amount.")
        if st.button("Draft memo" + (" with Gemini" if api_key else "")):
            with st.spinner("Drafting..."):
                key = api_key if api_key and ai_allowed() else None
                st.session_state["memo"] = (id(result), vendor, draft_memo(result, vendor, key))
        result_id, memo_vendor, memo = st.session_state.get("memo", (None, None, None))
        if memo and (result_id, memo_vendor) == (id(result), vendor):
            st.info(memo.note)
            st.markdown(text(memo.text))
            st.download_button("Download memo", memo.text, f"memo_{vendor[:40]}.md")


def exceptions_table(flags: pd.DataFrame) -> None:
    st.dataframe(flags[["vendor", "test", "date", "amount", "detail"]], hide_index=True,
                 column_config={"amount": st.column_config.NumberColumn(format="dollar"),
                                "date": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                "detail": st.column_config.TextColumn("why it was flagged", width="large")})


# ------------------------------------------------------------------ tab 4: known duplicates (two cities only)


def known_duplicates(cases: pd.DataFrame) -> None:
    n = cases["result"].value_counts()
    found, missed, unclear = (int(n.get(r, 0)) for r in ("Found", "Missed", "Can't be checked"))
    st.markdown(f"#### PaySift found {found} of {found + missed} confirmed duplicates that can be checked.")
    st.write("When a vendor was paid twice and gave the money back, the city wrote that on the credit. So for these "
             "payments the right answer is known, and PaySift can be checked against it.")
    st.dataframe(cases[["result", "vendor", "amount", "explanation", "text", "date"]], hide_index=True, height=560,
                 column_config={"amount": DOLLARS, "date": st.column_config.DateColumn("money returned",
                                                                                       format="YYYY-MM-DD"),
                                "text": "what the city wrote",
                                "explanation": st.column_config.TextColumn("why found or missed", width="large")})
    st.caption(f"For {unclear} more, the two payments can't be matched in the file, for example when one was made by card.")


# ------------------------------------------------------------------ page: accuracy


def accuracy() -> None:
    v = json.loads((ROOT / "results" / "validation.json").read_text())
    real = json.loads((ROOT / "results" / "real_duplicates.json").read_text())
    review, ranked, tests = v["review_list"], v["vendors"], pd.DataFrame(v["tests"])
    st.header("How accurate is it?")
    st.write("PaySift was checked in two ways: on real duplicate payments that cities confirmed, and on made-up ledgers "
             "with problems planted in them. These checks cover "
             f"{v['ledgers']} ledgers and three cities, so they were run beforehand with the default settings.")

    st.subheader("1. Real duplicate payments")
    st.markdown(f"**It found {real['found']} of the {real['both']} duplicates confirmed by Corona and Camas.** Before "
                "this check it found 12. These two cities label the credits they got back for duplicate payments, so the "
                "right answer is known. Open either one under *Review payments* to see every case.")
    used = {"Corona, CA": "Improving the rules", "Camas, WA": "Improving the rules",
            "Baton Rouge, LA": "Final check only, never used to improve the rules"}
    st.dataframe(pd.DataFrame(real["cities"]).assign(used=lambda d: d["city"].map(used))[
        ["city", "payments", "both", "found", "used"]], hide_index=True,
        column_config={"payments": st.column_config.NumberColumn(format="localized"), "both": "confirmed duplicates",
                       "used": "used for"})
    st.write("Because the rules were improved on Corona and Camas, their score is not independent. Baton Rouge is, but two "
             "cases are too few to prove much. PaySift still misses duplicates that are small, more than 30 days apart, "
             "or for an amount the vendor bills regularly.")
    st.caption("Payment files from Richmond, VA and Fulton County, GA were also used to find and fix weaknesses. "
               "They don't say which payments were duplicates, so there is no score for them.")

    st.subheader("2. Made-up ledgers with planted problems")
    st.write(f"Real files only confirm duplicates. To check all 12 tests, PaySift was run on {v['ledgers']} made-up ledgers "
             f"with {v['planted']:,} problems planted among {v['payments']:,} payments. They also contain innocent "
             "look-alikes, such as round retainers and invoices paid in instalments. None were used to choose the rules.")
    c = st.columns(4)
    card(c[0], "Correct: several signals", f"{review['several_precision']:.0%}", f"{review['several']:,} payments")
    card(c[1], "Correct: whole list", f"{review['precision']:.0%}", f"{review['base_rate']:.1%} at random")
    card(c[2], "Problems found", f"{review['recall']:.0%}", "of main problems",
         help="Planted duplicates, splits and unusually large payments.")
    card(c[3], "High priority vendors", f"{ranked['high_precision']:.0%}", f"had one; all: {ranked['base_rate']:.0%}",
         help="Share of High priority vendors with a planted problem, next to the share of all vendors.")
    st.write("Payments with several signals are the reliable part of the list. Most single-signal flags are false "
             "alarms, and some problems are missed. "
             "The list tells a reviewer where to look first. It does not replace looking.")

    def percent(label: str, meaning: str):
        return st.column_config.NumberColumn(label, format="%.0f%%", help=meaning)

    ranks, splits = pd.DataFrame(v["rankings"]), pd.DataFrame(v["splits"])
    for table in (tests, ranks, splits):  # 0.42 -> 42%
        shares = table.columns.intersection(["precision", "recall", "top_10", "top_25"])
        table[shares] *= 100

    columns = {"label": "test", "rule": st.column_config.TextColumn(width="large"),
               "precision": percent("correct flags", "Precision: of everything flagged, how much was planted"),
               "recall": percent("planted cases found", "Recall: of everything planted, how much was found"),
               "top_10": percent("top 10", "Share of the top 10 vendors with a planted problem"),
               "top_25": percent("top 25", "Share of the top 25 vendors with a planted problem"),
               "auc": st.column_config.NumberColumn(
                   "AUC", format="%.2f", help="Chance that a problem vendor is ranked above a clean one. 0.5 is a guess.")}
    st.markdown("**Results for each test**")
    st.dataframe(tests.assign(type=tests["main"].map({True: "main", False: "supporting"}))[
        ["label", "type", "planted", "flagged", "recall", "precision"]], hide_index=True, height=458, column_config=columns)

    st.markdown("**Is the score better than something simpler?**")
    st.write("Clearly better than ranking by money or by number of flags. About the same as just counting how many "
             "different tests a vendor triggers.")
    st.dataframe(ranks[["ranking", "top_10", "top_25", "auc"]], hide_index=True,
                 column_config=columns)

    st.markdown("**The hardest test: split payments**")
    st.write("Two ordinary payments often add up past the limit by chance. Each extra rule removes false alarms, "
             "but also misses more real cases. The default keeps the list short enough to check. "
             "Payments under a contract are skipped, because the contract was already approved.")
    st.dataframe(splits[["rule", "flagged", "recall", "precision"]], hide_index=True,
                 column_config=columns)

    with st.expander("How the score and the 12 tests work"):
        st.markdown("""
- Each **main** test adds 2 points and each **supporting** test adds 1.
- A test only counts if the vendor is flagged more often than average for its number of payments.
  Otherwise the busiest vendors would always come first.
- **High** is 4 or more, **Medium** is 2 or 3, and the rest are **Low**.
""")
        st.dataframe(methodology_frame(AnalysisConfig()), hide_index=True)


# ------------------------------------------------------------------ page: upload


def upload(config: AnalysisConfig, api_key: str | None) -> None:
    st.header("Upload your file")
    st.write("Upload a CSV or Excel file of outgoing payments. It is processed in memory on the server and not "
             "stored. This is a public demo, so please do not upload confidential data.")
    file = st.file_uploader("Payments file", type=["csv", "xlsx", "xls", "txt"])
    if file is None:
        st.caption("No file to hand? Try the [sample file](https://github.com/affan-h/paysift/blob/main/data/demo/"
                   "synthetic_payments.csv).")
        return
    try:
        raw = read_table(file.name, file.getvalue())
    except Exception as error:
        st.error(f"Could not read the file: {error}")
        return
    st.dataframe(raw.head(5), hide_index=True)
    st.caption(f"First 5 of {len(raw):,} rows")

    st.subheader("Match your columns")
    guess = suggest_mapping(raw)
    file_key = f"{file.name}_{file.size}"
    ai_guess = st.session_state.get(f"ai_{file_key}", {})
    if guess.confident:
        st.write("PaySift matched these automatically. Check them, then run the tests.")
    else:
        st.warning("PaySift is not sure about these matches, so please check each one.")
        if api_key:
            st.caption("Gemini would see the column names and the format of 5 values per column, "
                       "such as 'Aaaa 99' for 'Acme 42'. It never sees the values.")
        if api_key and st.button("Suggest matches with Gemini"):
            try:
                if not ai_allowed():
                    raise RuntimeError("limit for this visit reached")
                with st.spinner("Asking Gemini..."):
                    ai_guess = st.session_state[f"ai_{file_key}"] = suggest_mapping_ai(raw, api_key)
            except Exception as error:
                reason = error if isinstance(error, RuntimeError) else type(error).__name__
                st.error(f"Gemini is unavailable ({reason}). "
                         "Please match the columns yourself.")

    options = ["(none)", *map(str, raw.columns)]
    best_guess = {**guess.mapping, **ai_guess}
    mapping = {}
    grid = st.columns(3)
    for i, field in enumerate(STANDARD_FIELDS):
        default = best_guess.get(field)
        chosen = grid[i % 3].selectbox(
            field.replace("_", " ").capitalize() + (" (required)" if field in REQUIRED_FIELDS else ""), options,
            index=options.index(default) if default in options else 0, help=FIELD_DESCRIPTIONS[field],
            key=f"{file_key}_{field}_{default}")
        if chosen != "(none)":
            mapping[field] = chosen
    restrict = st.checkbox("Leave out months that look incomplete", True)

    missing = [f for f in REQUIRED_FIELDS if f not in mapping]
    if missing:
        st.error(f"Please match the required fields: {', '.join(missing)}")
    elif len(set(mapping.values())) < len(mapping):
        st.error("Each column can only be used once.")
    elif st.button("Run the 12 tests", type="primary"):
        try:
            run_live("upload", raw, mapping, config, restrict)
        except Exception as error:
            st.error(f"The analysis failed: {error}")
            return
        st.session_state["upload"] = {"name": file.name, "raw": raw, "mapping": mapping, "restrict": restrict}
        st.session_state["show_upload"] = True
        st.rerun()


# ------------------------------------------------------------------ page


def excel_button(result, title: str) -> None:
    """Building the workbook takes a few seconds, so it only happens when asked for."""
    if st.button("Prepare Excel report", width="stretch"):
        with st.spinner("Building the workbook..."):
            st.session_state["excel"] = (id(result), build_workbook(result, title))
    result_id, workbook = st.session_state.get("excel", (None, None))
    if result_id == id(result):
        st.download_button("Download Excel report", workbook, "paysift_review.xlsx", width="stretch", type="primary")


def main() -> None:
    st.set_page_config(page_title="PaySift", page_icon="🔎", layout="wide")
    if st.session_state.pop("show_upload", False):  # a file was just analysed: jump to its overview
        st.session_state.update(page=REVIEW, dataset="upload", tab=TABS[0])
    page, dataset, config, api_key = sidebar()
    if page == ACCURACY:
        return accuracy()
    if page == UPLOAD:
        return upload(config, api_key)

    if dataset == "upload":
        up = st.session_state["upload"]
        title, about, notes = up["name"], "Your uploaded file", None
        raw, mapping, restrict = up["raw"], up["mapping"], up["restrict"]
    else:
        ds = DATASETS[dataset]
        title, about, notes = ds.title, f"Source: {ds.source}", ds.notes
        raw, mapping, restrict = open_file(dataset), ds.mapping, not ds.whole_file
    left, right = st.columns([4, 1], vertical_alignment="center")
    left.header(title)
    left.caption(about, help=notes)

    run = st.session_state.get("runs", {}).get(dataset)
    progress = st.container()
    page_body = st.empty()  # so it can be cleared when a new run starts
    with page_body.container():
        if run is None:
            start = before_run(raw, mapping)
        else:
            with right:
                excel_button(run.result, f"PaySift review: {title}")
            start = after_run(run, config, api_key)
    if start:
        page_body.empty()
        with progress:
            run_live(dataset, raw, mapping, config, restrict)
        st.rerun()


def before_run(raw: pd.DataFrame, mapping: dict) -> bool:
    """The file as it arrived, and the button that starts the analysis."""
    st.markdown(f"#### {len(raw):,} rows, not checked yet")
    start = st.button("Run the 12 tests", type="primary")
    st.caption("PaySift works through the whole file while you watch. A large file can take a minute or more.")
    st.dataframe(raw[list(mapping.values())].sample(min(12, len(raw)), random_state=1), hide_index=True)
    st.caption("12 rows picked from the file, unchanged, with the columns PaySift uses.")
    return start


def after_run(run: Run, config: AnalysisConfig, api_key: str | None) -> bool:
    """The results. Returns True if the user asks for a new run."""
    result, start = run.result, False
    if config != result.config:
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.warning("You changed the settings. The results below still use the old ones.")
        start = right.button("Run again", type="primary", width="stretch")
    with st.expander(f"Checked {result.rows_in_file:,} rows in {run.seconds:.1f} seconds. See each step"):
        st.markdown(text("\n".join(f"{i}. {line}" for i, line in enumerate(run.log, 1))))

    tabs = st.tabs(TABS + ["Known duplicates"] * (run.known is not None), key="tab", on_change="rerun")
    with tabs[0]:
        overview(result)
    with tabs[1]:
        vendors(result, api_key)
    with tabs[2]:
        payments(result)
    if run.known is not None:
        with tabs[3]:
            known_duplicates(run.known)
    return start


main()
