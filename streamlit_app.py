"""PaySift web app.

    streamlit run streamlit_app.py

Pick a bundled dataset (real Chicago and Kansas City payments, or the
synthetic ledger used for validation) or upload your own file.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from paysift import AnalysisConfig, run_analysis
from paysift.ai import draft_vendor_memo, get_api_key, suggest_mapping_ai, vendor_facts
from paysift.checks import TEST_LABELS, TEST_SHORT
from paysift.config import FIELD_DESCRIPTIONS, REQUIRED_FIELDS, STANDARD_FIELDS
from paysift.demo import DATASETS, RESULTS_DIR, load_raw, load_result
from paysift.export import build_workbook, methodology_frame
from paysift.insights import headline_findings, money, test_summary
from paysift.mapping import suggest_mapping

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="PaySift: payment risk analytics", page_icon="🔎", layout="wide")

# Validated categorical slots (blue, orange) and reserved status colours.
BLUE, ORANGE, GREY = "#257de0", "#f47230", "#9c9c9c"
STATUS = {"High": "#dc3c3d", "Medium": "#fbb315", "Low": "#0aac23"}
INK, INK2 = "#191919", "#666666"
DQ_ICON = {"pass": "✅ pass", "info": "ℹ️ info", "warn": "⚠️ warn", "fail": "⛔ fail"}


def style(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=50, b=10), plot_bgcolor="white", paper_bgcolor="white",
        font=dict(color=INK, size=13), hoverlabel=dict(bgcolor="white", font_color=INK),
        title=dict(x=0, xanchor="left", y=0.98, yanchor="top", font=dict(size=16)),
        legend=dict(orientation="h", yanchor="top", y=-0.12, x=0, font=dict(color=INK2)),
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False, linecolor="#d0d0d0", tickfont=dict(color=INK2), title_font=dict(color=INK2))
    fig.update_yaxes(gridcolor="#eeeeee", zeroline=False, tickfont=dict(color=INK2), title_font=dict(color=INK2))
    return fig


# ------------------------------------------------------------------ data loading


@st.cache_resource(show_spinner=False)
def demo_default(key: str):
    return load_result(RESULTS_DIR / key)


@st.cache_resource(show_spinner=False, max_entries=6)
def demo_custom(key: str, cfg_json: str):
    ds = DATASETS[key]
    return run_analysis(load_raw(key), ds.mapping, AnalysisConfig(**json.loads(cfg_json)),
                        restrict_to_coverage=key != "synthetic")


@st.cache_data(show_spinner=False, max_entries=4)
def workbook_bytes(_result, cache_key: str, title: str) -> bytes:
    return build_workbook(_result, title)


def read_upload(file) -> pd.DataFrame:
    if file.name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(file, dtype=str)
    raw = file.getvalue()
    for enc in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(raw), dtype=str, encoding=enc, sep=None, engine="python")
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode the file")


# ------------------------------------------------------------------ sidebar

st.sidebar.title("🔎 PaySift")
st.sidebar.caption("Payment risk analytics for internal audit")
choice = st.sidebar.radio(
    "Data", ["chicago", "kansas_city", "synthetic", "upload"],
    format_func=lambda k: {"upload": "📤 Upload your own file"}.get(k, DATASETS.get(k).title if k in DATASETS else k),
)

with st.sidebar.expander("Test settings", expanded=False):
    d = AnalysisConfig()
    threshold = st.number_input("Approval limit", 100.0, 1e9, d.approval_threshold, step=500.0,
                                help="Public datasets do not state one; set your organisation's real limit.")
    materiality = st.number_input("Materiality (ignore near-duplicates / outliers below)", 0.0, 1e9,
                                  d.materiality, step=100.0)
    near_days = st.slider("Near-duplicate window (days)", 1, 60, d.near_duplicate_days)
    split_days = st.slider("Split-payment window (days)", 0, 14, d.split_window_days)
cfg = AnalysisConfig(approval_threshold=threshold, materiality=materiality, near_duplicate_days=near_days,
                     split_window_days=split_days)
is_default_cfg = cfg == AnalysisConfig()

with st.sidebar.expander("AI assistant (optional)", expanded=False):
    secret_key = None
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        pass
    typed_key = st.text_input("Gemini API key", type="password",
                              help="Used only for the memo and column-mapping helpers. Not stored.")
    api_key = get_api_key(typed_key or secret_key)
    st.caption("✅ AI features on" if api_key else "AI features off: PaySift works fully without them.")

st.sidebar.markdown("---")
st.sidebar.caption("Every flag is an **exception for review**, a reason to look, never a finding of fraud.")

# ------------------------------------------------------------------ get a result

result, title = None, ""
if choice == "upload":
    st.title("Analyse your own payments file")
    st.write("Upload a CSV or Excel file of outgoing payments: vendor payments, expense claims or claim payouts. "
             "The file is processed in memory and not stored.")
    up = st.file_uploader("Payments file", type=["csv", "xlsx", "xls", "txt"])
    if up is None:
        st.info("Tip: download the [synthetic sample](https://github.com/affan-h/paysift/blob/main/data/demo/"
                "synthetic_payments.csv) to try the upload flow.")
        st.stop()
    try:
        raw = read_upload(up)
    except Exception as exc:
        st.error(f"Could not read the file: {exc}")
        st.stop()
    st.write(f"**{len(raw):,} rows, {raw.shape[1]} columns.** Preview:")
    st.dataframe(raw.head(5), width="stretch")

    sug = suggest_mapping(raw)
    state_key = f"map_{up.name}_{up.size}"
    if state_key not in st.session_state:
        st.session_state[state_key] = sug.mapping
    st.subheader("1. Confirm the column mapping")
    if not sug.confident:
        st.warning("The automatic mapping is not confident. Check the fields below"
                   + (" or ask the AI assistant." if api_key else "."))
        if api_key and st.button("✨ Suggest mapping with Gemini"):
            with st.spinner("Asking Gemini (sends column names and 5 sample rows)..."):
                try:
                    st.session_state[state_key] = {**st.session_state[state_key], **suggest_mapping_ai(raw, api_key)}
                except Exception as exc:
                    st.error(f"Gemini unavailable ({type(exc).__name__}). Map the columns manually.")
    cols = ["(none)"] + list(map(str, raw.columns))
    current = st.session_state[state_key]
    mapping = {}
    grid = st.columns(3)
    for i, f in enumerate(STANDARD_FIELDS):
        with grid[i % 3]:
            default = current.get(f)
            label = f"{f}{' *' if f in REQUIRED_FIELDS else ''}"
            conf = sug.matches.get(f)
            sel = st.selectbox(label, cols, index=cols.index(default) if default in cols else 0,
                               help=FIELD_DESCRIPTIONS[f] + (f" (auto: {conf.reason})" if conf else ""), key=f"{state_key}_{f}")
            if sel != "(none)":
                mapping[f] = sel
    missing = [f for f in REQUIRED_FIELDS if f not in mapping]
    if len(set(mapping.values())) < len(mapping):
        st.error("Each column can only be used once.")
        st.stop()
    if missing:
        st.error(f"Map the required fields: {', '.join(missing)}")
        st.stop()
    restrict = st.checkbox("Analyse only the best-covered period (drop months with unusually low volume)", True)
    if st.button("2. Run analysis", type="primary") or st.session_state.get("ran") == (state_key, json.dumps(mapping)):
        st.session_state["ran"] = (state_key, json.dumps(mapping))
        with st.spinner("Running data quality checks and audit tests..."):
            try:
                result = run_analysis(raw, mapping, cfg, restrict_to_coverage=restrict)
            except Exception as exc:
                st.error(f"Analysis failed: {exc}")
                st.stop()
        title = f"PaySift review: {up.name}"
    else:
        st.stop()
else:
    ds = DATASETS[choice]
    title = f"PaySift review: {ds.title}"
    if is_default_cfg and (RESULTS_DIR / choice / "meta.json").exists():
        result = demo_default(choice)
    else:
        with st.spinner("Re-running the tests with your settings (Chicago takes about 30 seconds)..."):
            result = demo_custom(choice, cfg.model_dump_json())
    st.title(ds.title)
    st.caption(f"Source: {ds.source}")
    with st.expander("About this dataset"):
        st.write(ds.notes)

if result is None or result.payments.empty:
    st.warning("No usable payments after the data quality step.")
    st.stop()

s = result.summary
cache_key = f"{choice}-{cfg.model_dump_json()}-{s['payments_analysed']}-{s['payments_flagged']}"

top = st.columns([4, 1])
top[0].markdown("Flags are **exceptions for review**: patterns worth a second look, not conclusions.")
with top[1]:
    if st.button("📥 Prepare Excel workbook", width="stretch"):
        st.session_state["xlsx"] = cache_key
    if st.session_state.get("xlsx") == cache_key:
        with st.spinner("Building workbook..."):
            data = workbook_bytes(result, cache_key, title)
        st.download_button("Download .xlsx", data, file_name="paysift_review.xlsx", width="stretch",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

k = st.columns(5)
k[0].metric("Payments analysed", f"{s['payments_analysed']:,}", help=f"{s['rows_in_file']:,} rows in file")
k[1].metric("Total paid", money(s["total_paid"]), help=f"{s['start']:%d %b %Y} to {s['end']:%d %b %Y}")
k[2].metric("Payments flagged", f"{s['payments_flagged']:,}", f"{s['pct_payments_flagged']}% of payments",
            delta_color="off", delta_arrow="off")
k[3].metric("Amount flagged", money(s["amount_flagged"]))
k[4].metric("High-priority vendors", f"{s['high_priority_vendors']:,}", f"of {s['vendors_flagged']:,} flagged",
            delta_color="off", delta_arrow="off")

tabs = st.tabs(["Overview", "Vendor risk", "Exceptions", "Data quality", "Benford's Law", "Vendor names",
                "How accurate is it?", "Method"])

# ------------------------------------------------------------------ overview
with tabs[0]:
    st.subheader("Headline findings")
    for h in headline_findings(result):
        st.markdown(f"- {h}")
    c1, c2 = st.columns(2)
    ts = test_summary(result)
    with c1:
        t = ts.sort_values("exceptions")
        fig = go.Figure(go.Bar(
            x=t["exceptions"], y=t["test"].map(TEST_SHORT), orientation="h", marker_color=BLUE,
            customdata=t[["vendors"]].assign(amount=t["amount"].map(lambda a: "" if pd.isna(a) else money(a))),
            hovertemplate="<b>%{x:,} exceptions</b><br>%{y}<br>%{customdata[0]:,} vendors  %{customdata[1]}"
                          "<extra></extra>",
            text=t["exceptions"].map("{:,}".format), textposition="outside", textfont_color=INK2,
        ))
        fig.update_layout(title="Exceptions by test")
        fig.update_xaxes(title="Exceptions", showticklabels=False, range=[0, t["exceptions"].max() * 1.18])
        st.plotly_chart(style(fig, 420), width="stretch", config={"displayModeBar": False})
    with c2:
        vr = result.vendor_ranking.nlargest(12, "flagged_amount").sort_values("flagged_amount")
        fig = go.Figure(go.Bar(
            x=vr["flagged_amount"], y=vr["vendor"].str[:38], orientation="h", marker_color=BLUE,
            customdata=vr[["risk_score", "priority", "flagged_payments"]],
            hovertemplate="<b>%{x:$,.0f} flagged</b><br>%{y}<br>Score %{customdata[0]} (%{customdata[1]}), "
                          "%{customdata[2]} payments<extra></extra>",
        ))
        fig.update_layout(title="Where the flagged dollars are (top 12 vendors)")
        fig.update_xaxes(title="Flagged amount", tickformat="$.2s")
        st.plotly_chart(style(fig, 420), width="stretch", config={"displayModeBar": False})
    with st.expander("Table view"):
        st.dataframe(ts.drop(columns="test"), width="stretch", hide_index=True,
                     column_config={"amount": st.column_config.NumberColumn("amount", format="$%.0f")})

# ------------------------------------------------------------------ vendor risk
with tabs[1]:
    vr = result.vendor_ranking
    pc = vr["priority"].value_counts()
    cols = st.columns(3)
    for c, p in zip(cols, ["High", "Medium", "Low"]):
        c.markdown(f"<div style='border-left:6px solid {STATUS[p]};padding:6px 12px'>"
                   f"<span style='color:{INK2}'>{p} priority</span><br>"
                   f"<span style='font-size:1.6rem;color:{INK}'><b>{int(pc.get(p, 0)):,}</b></span> vendors</div>",
                   unsafe_allow_html=True)
    st.write("")
    f1, f2, f3 = st.columns([1, 2, 2])
    pri = f1.multiselect("Priority", ["High", "Medium", "Low"], ["High", "Medium"])
    tests = f2.multiselect("Triggered test", list(TEST_LABELS), format_func=TEST_LABELS.get)
    q = f3.text_input("Search vendor")
    view = vr[vr["priority"].isin(pri)] if pri else vr
    if tests:
        hit = result.score_breakdown[result.score_breakdown["test"].isin(tests)]["vendor"].unique()
        view = view[view["vendor"].isin(hit)]
    if q:
        view = view[view["vendor"].str.contains(q.upper(), regex=False)]
    st.caption(f"{len(view):,} vendors. Score = test points + materiality points (see Method).")
    st.dataframe(
        view[["rank", "vendor", "risk_score", "priority", "reasons", "flagged_payments", "flagged_amount",
              "payments", "total_paid", "pct_of_vendor_spend_flagged"]],
        width="stretch", hide_index=True, height=360,
        column_config={
            "risk_score": st.column_config.ProgressColumn("score", min_value=0,
                                                          max_value=float(vr["risk_score"].max() or 1), format="%.1f"),
            "flagged_amount": st.column_config.NumberColumn("flagged $", format="$%.0f"),
            "total_paid": st.column_config.NumberColumn("total paid", format="$%.0f"),
            "pct_of_vendor_spend_flagged": st.column_config.NumberColumn("% spend flagged", format="%.1f%%"),
            "reasons": st.column_config.TextColumn("reasons (hits)", width="large"),
        },
    )

    st.subheader("Drill down")
    options = view["vendor"].head(500).tolist() or vr["vendor"].head(500).tolist()
    vendor = st.selectbox("Vendor", options)
    if vendor:
        row = vr.set_index("vendor").loc[vendor]
        m = st.columns(5)
        m[0].metric("Rank", f"{int(row['rank']):,} of {len(vr):,}")
        m[1].metric("Risk score", f"{row['risk_score']}", row["priority"], delta_color="off", delta_arrow="off")
        m[2].metric("Payments", f"{int(row['payments']):,}")
        m[3].metric("Total paid", money(row["total_paid"]))
        m[4].metric("Flagged", money(row["flagged_amount"]), f"{int(row['flagged_payments'])} payments",
                    delta_color="off", delta_arrow="off")
        st.caption(f"Recorded as: {row['raw_names']}")

        pay = result.payments[result.payments["vendor"] == vendor]
        exc = result.exceptions[result.exceptions["vendor"] == vendor]
        why = (exc.dropna(subset=["row_id"]).assign(label=lambda d: d["test"].map(TEST_LABELS))
               .groupby("row_id")["label"].apply(lambda s: "<br>".join(sorted(set(s)))))
        pay = pay.assign(flags=pay["row_id"].map(why))
        c1, c2 = st.columns([3, 2])
        with c1:
            fig = go.Figure()
            for name, sub, color, size in [("Not flagged", pay[pay["flags"].isna()], GREY, 7),
                                           ("Exception for review", pay[pay["flags"].notna()], ORANGE, 9)]:
                if sub.empty:
                    continue
                fig.add_trace(go.Scatter(
                    x=sub["date"], y=sub["amount"].abs().clip(lower=0.01), mode="markers", name=name,
                    marker=dict(color=color, size=size, line=dict(color="white", width=1)),
                    customdata=sub[["flags"]].fillna("").assign(amt=sub["amount"]),
                    hovertemplate="<b>%{customdata[1]:$,.2f}</b><br>%{x|%d %b %Y}<br>%{customdata[0]}<extra></extra>",
                ))
            fig.update_layout(title="Every payment to this vendor (log scale)")
            fig.update_yaxes(type="log", title="Amount", tickformat="$,.0f")
            st.plotly_chart(style(fig, 380), width="stretch", config={"displayModeBar": False})
        with c2:
            bd = result.score_breakdown[result.score_breakdown["vendor"] == vendor].sort_values("points")
            fig = go.Figure(go.Bar(
                x=bd["points"], y=bd["test"].map(TEST_SHORT), orientation="h", marker_color=BLUE,
                customdata=bd[["hits", "weight"]],
                hovertemplate="<b>%{x} points</b><br>%{y}<br>%{customdata[0]} hits, weight %{customdata[1]}"
                              "<extra></extra>",
                text=bd["points"], textposition="outside", textfont_color=INK2,
            ))
            fig.update_layout(title=f"Score: test points (+{row['materiality_points']} materiality)")
            fig.update_xaxes(showticklabels=False, range=[0, float(bd["points"].max()) * 1.2])
            st.plotly_chart(style(fig, 380), width="stretch", config={"displayModeBar": False})

        st.dataframe(
            exc.assign(test=exc["test"].map(TEST_LABELS)).sort_values(["test", "date"])
            [["test", "date", "amount", "detail", "row_id"]],
            width="stretch", hide_index=True,
            column_config={"amount": st.column_config.NumberColumn(format="$%.2f"),
                           "date": st.column_config.DateColumn(format="YYYY-MM-DD"),
                           "row_id": st.column_config.NumberColumn("source row", format="%d")},
        )

        st.markdown("#### Review memo")
        st.caption("Drafted from the computed facts only. With a Gemini key the wording is AI-written; a check "
                   "rejects any draft containing a number that is not in the facts. Without a key a template is used.")
        memo_key = f"memo_{cache_key}_{vendor}"
        if st.button("✍️ Draft review memo" + (" with Gemini" if api_key else "")):
            with st.spinner("Drafting..."):
                st.session_state[memo_key] = draft_vendor_memo(vendor_facts(result, vendor), api_key)
        memo = st.session_state.get(memo_key)
        if memo:
            for w in memo.warnings:
                st.info(w)
            st.caption("Source: " + ("✨ Gemini (grounding check passed)" if memo.source == "gemini" else "template"))
            st.markdown(memo.text)
            st.download_button("Download memo (.md)", memo.text, file_name=f"memo_{vendor[:40]}.md")

# ------------------------------------------------------------------ exceptions
with tabs[2]:
    e = result.exceptions
    f1, f2, f3 = st.columns([2, 1, 2])
    pick = f1.multiselect("Tests", sorted(e["test"].unique()), format_func=TEST_LABELS.get)
    min_amt = f2.number_input("Minimum amount", 0.0, value=0.0, step=1000.0)
    vq = f3.text_input("Vendor contains")
    view = e if not pick else e[e["test"].isin(pick)]
    view = view[view["amount"].abs().fillna(0) >= min_amt]
    if vq:
        view = view[view["vendor"].str.contains(vq.upper(), regex=False)]
    rank = result.vendor_ranking.set_index("vendor")["rank"]
    extra = [c for c in ["payment_id", "invoice_number", "department", "description"] if c in result.payments]
    view = view.merge(result.payments[["row_id", *extra]], on="row_id", how="left")
    view = view.assign(test=view["test"].map(TEST_LABELS), vendor_rank=view["vendor"].map(rank))
    st.caption(f"{len(view):,} exceptions")
    st.dataframe(view.sort_values(["vendor_rank", "test"]).head(20_000),
                 width="stretch", hide_index=True, height=520,
                 column_config={"amount": st.column_config.NumberColumn(format="$%.2f"),
                                "date": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                "detail": st.column_config.TextColumn("why flagged", width="large")})
    st.download_button("Download these exceptions (CSV)", view.to_csv(index=False), "exceptions.csv")

# ------------------------------------------------------------------ data quality
with tabs[3]:
    st.write("Checks run **before** any test. Rows with no vendor, amount or date are excluded; incomplete "
             "periods are left out so they do not distort the comparison.")
    dq = result.data_quality.assign(status=result.data_quality["status"].map(DQ_ICON))
    st.dataframe(dq, width="stretch", hide_index=True,
                 column_config={"detail": st.column_config.TextColumn(width="large")})
    mr = result.monthly_rows
    if not mr.empty:
        fig = go.Figure()
        for name, sub, color in [("Analysed", mr[mr["analysed"]], BLUE), ("Left out (incomplete)", mr[~mr["analysed"]], GREY)]:
            if len(sub):
                fig.add_trace(go.Bar(x=sub["month"], y=sub["rows"], name=name, marker_color=color,
                                     hovertemplate="<b>%{y:,} rows</b><br>%{x|%b %Y}<extra></extra>"))
        fig.update_layout(title="Rows per month in the file", barmode="overlay")
        fig.update_yaxes(title="Rows")
        st.plotly_chart(style(fig, 340), width="stretch", config={"displayModeBar": False})
    st.markdown("**Column mapping used**")
    st.json(result.mapping, expanded=False)

# ------------------------------------------------------------------ benford
with tabs[4]:
    st.write(f"First-two-digit test on **{result.benford_n:,}** amounts of 10 or more. Mean absolute deviation "
             f"(MAD) **{result.benford_mad:.4f}**: **{result.benford_conformity}** (Nigrini cut-offs: 0.0012 close, "
             "0.0018 acceptable, 0.0022 marginal).")
    bt = result.benford_digits
    if not bt.empty:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=bt["digits"], y=bt["observed"], name="Observed", marker_color=BLUE,
                             customdata=bt[["count", "z"]],
                             hovertemplate="<b>%{y:.2%}</b> start with %{x}<br>%{customdata[0]:,} amounts, "
                                           "z = %{customdata[1]}<extra></extra>"))
        fig.add_trace(go.Scatter(x=bt["digits"], y=bt["expected"], name="Benford expected", mode="lines",
                                 line=dict(color=ORANGE, width=2),
                                 hovertemplate="Expected %{y:.2%}<extra></extra>"))
        fig.update_layout(title="Share of amounts by first two digits")
        fig.update_xaxes(title="First two digits", dtick=10)
        fig.update_yaxes(title="Share of amounts", tickformat=".0%")
        st.plotly_chart(style(fig, 400), width="stretch", config={"displayModeBar": False})
    if not result.benford_spikes.empty:
        st.markdown("**Most over-represented digit pairs, and the amounts behind them**")
        st.dataframe(result.benford_spikes, width="stretch", hide_index=True)
        st.caption("Spikes usually come from fixed fees, price lists or standard reimbursements. They tell you "
                   "where to look, not that anything is wrong.")
    vb = result.vendor_benford
    if not vb.empty:
        st.markdown("**Per-vendor first-digit test** (vendors with 50+ payments spanning two orders of magnitude)")
        st.dataframe(vb.sort_values("mad", ascending=False), width="stretch", hide_index=True)

# ------------------------------------------------------------------ names
with tabs[5]:
    nv = result.name_variants
    st.write("Names are first cleaned (case, punctuation, legal suffixes such as Inc / LLC / Co.) and merged. "
             "Names that are **similar but not identical** are listed here and never merged automatically: "
             "two vendor records for one supplier can hide duplicate payments.")
    if nv.empty:
        st.success("No near-identical vendor names found.")
    else:
        st.caption(f"{nv['cluster_id'].nunique():,} groups, largest spend first")
        st.dataframe(nv, width="stretch", hide_index=True,
                     column_config={"total": st.column_config.NumberColumn(format="$%.0f")})

# ------------------------------------------------------------------ validation
with tabs[6]:
    vpath = ROOT / "results" / "validation.json"
    if vpath.exists():
        v = json.loads(vpath.read_text())
        st.write(f"Measured on a synthetic ledger of **{v['payments']:,} payments** to {v['vendors']} vendors with "
                 f"**{v['planted_rows']} planted anomalies** (`scripts/validate.py`, seed {v['seed']}). Precision = "
                 "share of flags that were planted; recall = share of planted anomalies found.")
        tbl = pd.DataFrame(v["row_tests"] + v["vendor_tests"])[["label", "planted", "flagged", "true_positives",
                                                                 "precision", "recall"]]
        st.dataframe(tbl, width="stretch", hide_index=True,
                     column_config={"precision": st.column_config.ProgressColumn(format="%.2f", min_value=0, max_value=1),
                                    "recall": st.column_config.ProgressColumn(format="%.2f", min_value=0, max_value=1)})
        rk = v["ranking"]
        c = st.columns(4)
        c[0].metric("Precision in top 10 vendors", f"{rk['precision_at_10']:.0%}")
        c[1].metric("Precision in top 25", f"{rk['precision_at_25']:.0%}")
        c[2].metric("ROC AUC", f"{rk['roc_auc']:.3f}")
        c[3].metric("High priority that were planted", f"{rk['high_priority_that_are_risky']} of {rk['high_priority_vendors']}")
        st.markdown("**Split payments: each rule condition trades recall for precision**")
        st.dataframe(pd.DataFrame(v["split_tradeoff"]), width="stretch", hide_index=True,
                     column_config={"precision": st.column_config.NumberColumn(format="%.2f"),
                                    "recall": st.column_config.NumberColumn(format="%.2f")})
    else:
        st.info("Run `python scripts/validate.py` to generate validation results.")

# ------------------------------------------------------------------ method
with tabs[7]:
    st.dataframe(methodology_frame(result.config), width="stretch", hide_index=True,
                 column_config={"Why it matters": st.column_config.TextColumn(width="large")})
    st.markdown(f"""
**Risk score** = Σ over tests of *weight × (1 + min(1, log10(hits)))* + materiality points
- one hit earns the test's weight; 10 or more hits earn twice the weight (repeat hits matter, with diminishing returns)
- materiality: up to {result.config.materiality_points:.0f} points by the vendor's flagged dollars (percentile among flagged vendors)
- **High** ≥ 75, **Medium** ≥ 40, otherwise **Low**

Runtime for this dataset: {result.timings.get('total', 0)} s.
""")
