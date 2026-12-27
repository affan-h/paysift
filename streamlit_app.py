"""PaySift web app.   Run with: streamlit run streamlit_app.py

The page has four tabs, one function each:
    overview  ->  vendors to review  ->  how accurate is it?  ->  upload your file

The analysis itself lives in the paysift/ package. This file only shows it.
Colours and charts are in app_style.py.
"""

import io
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from app_style import (benford_chart, card, months_chart, payments_chart, score_chart, tests_chart, text,
                       top_vendors_chart)
from paysift import AnalysisConfig, run_analysis
from paysift.ai import draft_vendor_memo, get_api_key, suggest_mapping_ai, vendor_facts
from paysift.checks import TEST_LABELS
from paysift.config import FIELD_DESCRIPTIONS, REQUIRED_FIELDS, STANDARD_FIELDS
from paysift.demo import DATASETS, RESULTS_DIR, load_raw, load_result
from paysift.export import build_workbook, methodology_frame
from paysift.insights import headline_findings, money, plain_reasons, test_summary
from paysift.mapping import suggest_mapping

ROOT = Path(__file__).resolve().parent
TABS = ["Overview", "Vendors to review", "How accurate is it?", "Upload your file"]
DOLLARS = st.column_config.NumberColumn(format="dollar")


# ------------------------------------------------------------------ getting a result


@st.cache_resource(show_spinner=False)
def saved_result(key: str):
    """Demo results are computed in advance, so the app opens instantly."""
    return load_result(RESULTS_DIR / key)


@st.cache_resource(show_spinner="Re-running the tests with your settings (Chicago takes about 30 seconds)...",
                   max_entries=6)
def rerun_demo(key: str, settings: str):
    config = AnalysisConfig(**json.loads(settings))
    return run_analysis(load_raw(key), DATASETS[key].mapping, config, restrict_to_coverage=key != "synthetic")


def get_result(dataset: str, config: AnalysisConfig):
    if dataset == "upload":
        up = st.session_state["upload"]
        if up["config"] != config:  # settings changed since the last run
            with st.spinner("Re-running the tests with your settings..."):
                up["result"] = run_analysis(up["raw"], up["mapping"], config, restrict_to_coverage=up["restrict"])
                up["config"] = config
        return up["result"]
    if config == AnalysisConfig():
        return saved_result(dataset)
    return rerun_demo(dataset, config.model_dump_json())


def read_file(file) -> pd.DataFrame:
    if file.name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(file, dtype=str)
    for encoding in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(file.getvalue()), dtype=str, encoding=encoding, sep=None, engine="python")
        except UnicodeDecodeError:
            continue
    raise ValueError("unknown text encoding")


# ------------------------------------------------------------------ sidebar


def sidebar() -> tuple[str, AnalysisConfig, str | None]:
    """Dataset picker and settings. Returns (dataset, config, Gemini key)."""
    st.logo(ROOT / "docs" / "images" / "logo.svg", size="large")
    names = {key: ds.title for key, ds in DATASETS.items()}
    if "upload" in st.session_state:
        names["upload"] = f"Your file: {st.session_state['upload']['name']}"
    with st.sidebar:
        dataset = st.radio("Dataset", list(names), format_func=names.get, key="dataset")
        with st.expander("Settings"):
            d = AnalysisConfig()
            config = AnalysisConfig(
                approval_threshold=st.number_input(
                    "Approval limit ($)", 100.0, 1e9, d.approval_threshold, step=500.0,
                    help="Payments above this need sign-off. The public datasets do not state one, "
                         "so 10,000 is an assumption."),
                materiality=st.number_input(
                    "Ignore small amounts below ($)", 0.0, 1e9, d.materiality, step=100.0,
                    help="Applies to near duplicates and unusually large payments."),
                near_duplicate_days=st.slider("Near-duplicate window (days)", 1, 60, d.near_duplicate_days),
                split_window_days=st.slider("Split-payment window (days)", 0, 14, d.split_window_days),
            )
            try:
                saved_key = st.secrets.get("GEMINI_API_KEY")
            except FileNotFoundError:  # no secrets file: the AI helpers are optional
                saved_key = None
            typed_key = st.text_input("Gemini API key (optional)", type="password",
                                      help="Only used to word the review memo and to help match columns. Not stored.")
        st.caption("A flag is a reason to look, never a finding of fraud.")
    return dataset, config, get_api_key(typed_key or saved_key)


# ------------------------------------------------------------------ tab 1: overview


def overview(result) -> None:
    s = result.summary
    st.markdown(text(f"#### {s['payments_flagged']:,} of {s['payments_analysed']:,} payments need a second look, "
                     f"worth {money(s['amount_flagged'])}."))
    c = st.columns(4)
    card(c[0], "Total paid", money(s["total_paid"]), f"{s['start']:%b %Y} to {s['end']:%b %Y}")
    card(c[1], "Payments flagged", f"{s['payments_flagged']:,}", f"{s['pct_payments_flagged']}% of payments")
    card(c[2], "Amount flagged", money(s["amount_flagged"]), f"{s['vendors_flagged']:,} vendors")
    card(c[3], "High priority", f"{s['high_priority_vendors']:,}", "vendors to review first")

    summary = test_summary(result)
    if summary.empty:
        st.success("Nothing was flagged: every test passed on this data.")
    else:
        top = result.vendor_ranking.iloc[0]
        # The first two findings repeat the numbers above, and the top vendor gets a simpler sentence here.
        findings = [f for f in headline_findings(result)[2:] if not f.startswith("Top of the review list")]
        st.subheader("What stands out")
        st.markdown(f"- Start with **{top['vendor']}**: it has the highest risk score ({top['risk_score']:.0f}) and "
                    f"triggered {top['tests_triggered']} of the 12 tests.")
        for finding in findings[:2]:
            st.markdown(text(f"- {finding}"))
        left, right = st.columns(2)
        with left:
            tests_chart(summary)
        with right:
            top_vendors_chart(result.vendor_ranking)
        with st.expander("More findings"):
            for finding in findings[2:]:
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
                 "A spike above the orange line shows an amount that repeats more than expected, often a fixed fee.")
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
    st.write("Vendors are ranked by risk score, so a reviewer knows where to start.")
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
            "flagged_payments": "payments flagged",
            "flagged_amount": st.column_config.NumberColumn("amount flagged", format="dollar"),
        },
    )
    if view.empty:
        st.info("No vendor matches these filters.")
    else:
        one_vendor(result, st.selectbox("Choose a vendor to look at", view["vendor"].head(500)), api_key)

    st.divider()
    with st.expander("All flagged payments"):
        flagged = result.exceptions.dropna(subset=["row_id"])  # leave out flags about a vendor as a whole
        flagged = flagged.assign(test=flagged["test"].map(TEST_LABELS))
        picked = st.multiselect("Test", sorted(flagged["test"].unique()))
        if picked:
            flagged = flagged[flagged["test"].isin(picked)]
        flagged = flagged.sort_values("amount", key=abs, ascending=False)
        st.caption(f"{len(flagged):,} flags, largest first. The table shows up to 5,000; the download has them all.")
        exceptions_table(flagged.head(5000))
        st.download_button("Download as CSV", flagged.to_csv(index=False), "flagged_payments.csv")


def one_vendor(result, vendor: str, api_key: str | None) -> None:
    row = result.vendor_ranking.set_index("vendor").loc[vendor]
    flags = result.exceptions[result.exceptions["vendor"] == vendor]
    st.subheader(vendor)
    c = st.columns(3)
    card(c[0], "Risk score", f"{row['risk_score']:.0f}", f"{row['priority']} priority, rank {row['rank']:,}")
    card(c[1], "Amount flagged", money(row["flagged_amount"]), f"{int(row['flagged_payments']):,} payments")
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
        score_chart(breakdown[breakdown["vendor"] == vendor], row["materiality_points"])

    with st.expander("Flagged payments for this vendor"):
        exceptions_table(flags.assign(test=flags["test"].map(TEST_LABELS)).sort_values(["test", "date"]))
    with st.expander("Review memo"):
        st.write("A short write-up for the audit file, using only the numbers on this page.")
        if st.button("Draft memo" + (" with Gemini" if api_key else "")):
            with st.spinner("Drafting..."):
                st.session_state["memo"] = (id(result), vendor, draft_vendor_memo(vendor_facts(result, vendor), api_key))
        result_id, memo_vendor, memo = st.session_state.get("memo", (None, None, None))
        if memo and (result_id, memo_vendor) == (id(result), vendor):
            for warning in memo.warnings:
                st.info(warning)
            st.markdown(text(memo.text))
            st.download_button("Download memo", memo.text, f"memo_{vendor[:40]}.md")


def exceptions_table(flags: pd.DataFrame) -> None:
    st.dataframe(flags[["vendor", "test", "date", "amount", "detail"]], hide_index=True,
                 column_config={"amount": st.column_config.NumberColumn(format="dollar"),
                                "date": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                "detail": st.column_config.TextColumn("why it was flagged", width="large")})


# ------------------------------------------------------------------ tab 3: accuracy


def accuracy(config: AnalysisConfig) -> None:
    v = json.loads((ROOT / "results" / "validation.json").read_text())
    st.write(f"Real payment data has no answer key. So PaySift was tested on a made-up ledger of "
             f"{v['payments']:,} payments with **{v['planted_rows']} suspicious payments planted in it**, "
             f"to see how many it finds. These results do not change with the dataset you pick.")
    rank = v["ranking"]
    tests = pd.DataFrame(v["row_tests"] + v["vendor_tests"])
    c = st.columns(3)
    card(c[0], "Top 10 vendors", f"{rank['precision_at_10']:.0%}", "had planted problems")
    card(c[1], "Top 25 vendors", f"{rank['precision_at_25']:.0%}", "had planted problems")
    card(c[2], "Tests that found everything", f"{(tests['recall'] == 1).sum()} of {len(tests)}",
         "caught 100% of planted cases")

    percent = {"precision": st.column_config.NumberColumn("correct flags", format="%.0f%%",
                                                          help="Precision: of everything flagged, how much was planted"),
               "recall": st.column_config.NumberColumn("planted cases found", format="%.0f%%",
                                                       help="Recall: of everything planted, how much was found")}
    st.subheader("Results for each test")
    split_rules = pd.DataFrame(v["split_tradeoff"])
    for table in (tests, split_rules):
        table[["recall", "precision"]] *= 100  # 0.42 -> 42%
    st.dataframe(tests[["label", "planted", "flagged", "recall", "precision"]], hide_index=True, height=458,
                 column_config={"label": "test", **percent})

    st.subheader("The hardest test: split payments")
    st.write("Two ordinary payments often add up past the limit by chance. Each extra rule below removes false "
             "alarms, but also misses some real cases. The default gives a reviewer a list short enough to check.")
    st.dataframe(split_rules[["rule", "flagged", "recall", "precision"]], hide_index=True,
                 column_config=percent)

    with st.expander("How the score and the 12 tests work"):
        st.markdown(f"""
- Each test a vendor triggers adds points. Strong evidence, such as a duplicate invoice, adds more than weak evidence, such as a weekend date.
- Repeat flags add more points, up to double.
- Larger flagged amounts add up to {config.materiality_points:.0f} points.
- **High** is 75 or more, **Medium** is 40 or more, and the rest are **Low**.
""")
        st.dataframe(methodology_frame(config), hide_index=True)


# ------------------------------------------------------------------ tab 4: upload


def upload(config: AnalysisConfig, api_key: str | None) -> None:
    st.write("Upload a CSV or Excel file of outgoing payments. It is processed in memory and not stored.")
    file = st.file_uploader("Payments file", type=["csv", "xlsx", "xls", "txt"])
    if file is None:
        st.caption("No file to hand? Try the [sample file](https://github.com/affan-h/paysift/blob/main/data/demo/"
                   "synthetic_payments.csv).")
        return
    try:
        raw = read_file(file)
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
        st.write("PaySift matched these automatically. Check them, then run the analysis.")
    else:
        st.warning("PaySift is not sure about these matches, so please check each one.")
        if api_key and st.button("Suggest matches with Gemini", help="Sends the column names and 5 sample rows"):
            try:
                with st.spinner("Asking Gemini..."):
                    ai_guess = st.session_state[f"ai_{file_key}"] = suggest_mapping_ai(raw, api_key)
            except Exception as error:
                st.error(f"Gemini is unavailable ({type(error).__name__}). Please match the columns yourself.")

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
    elif st.button("Run analysis", type="primary"):
        try:
            with st.spinner("Checking the data and running the 12 tests..."):
                result = run_analysis(raw, mapping, config, restrict_to_coverage=restrict)
        except Exception as error:
            st.error(f"The analysis failed: {error}")
            return
        if result.payments.empty:
            st.error("No usable payments were found. Check the vendor, amount and date columns.")
            return
        st.session_state["upload"] = {"name": file.name, "raw": raw, "mapping": mapping, "restrict": restrict,
                                      "config": config, "result": result}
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
        st.session_state["dataset"], st.session_state["tab"] = "upload", TABS[0]
    dataset, config, api_key = sidebar()
    result = get_result(dataset, config)

    if dataset == "upload":
        title, about = st.session_state["upload"]["name"], "Your uploaded file"
    else:
        title, about = DATASETS[dataset].title, f"Source: {DATASETS[dataset].source}"
    left, right = st.columns([4, 1], vertical_alignment="center")
    left.header(title)
    left.caption(about, help=None if dataset == "upload" else DATASETS[dataset].notes)
    with right:
        excel_button(result, f"PaySift review: {title}")

    tabs = st.tabs(TABS, key="tab", on_change="rerun")
    with tabs[0]:
        overview(result)
    with tabs[1]:
        vendors(result, api_key)
    with tabs[2]:
        accuracy(config)
    with tabs[3]:
        upload(config, api_key)


main()
