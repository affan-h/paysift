"""Colours and charts for the web app. No analysis happens here."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from paysift.checks import TEST_SHORT
from paysift.insights import money

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#9c9c9c"
INK, INK2 = "#191919", "#666666"


def text(sentence: str) -> str:
    """Streamlit reads $...$ as a maths formula, so dollar signs must be escaped."""
    return sentence.replace("$", r"\$")


def card(column, label: str, value: str, note: str, help: str | None = None) -> None:
    """One key number in a bordered card, with a short grey note under it."""
    column.metric(label, value, note, help=help, border=True, delta_color="off", delta_arrow="off")


def show(fig: go.Figure, title: str, height: int = 380) -> None:
    """Apply the shared look to a chart and draw it."""
    fig.update_layout(
        title=dict(text=title, x=0, font=dict(size=16)), height=height, margin=dict(l=10, r=10, t=50, b=10),
        plot_bgcolor="white", paper_bgcolor="white", font=dict(color=INK, size=13), bargap=0.25,
        legend=dict(orientation="h", y=-0.15, x=0),
    )
    fig.update_xaxes(showgrid=False, linecolor="#d0d0d0", tickfont=dict(color=INK2))
    fig.update_yaxes(gridcolor="#eeeeee", zeroline=False, tickfont=dict(color=INK2))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def bar_chart(names: pd.Series, values: pd.Series, labels: pd.Series, title: str, colors=BLUE) -> None:
    """Horizontal bars, largest at the top, with the value written at the end of each bar."""
    fig = go.Figure(go.Bar(x=values, y=names, orientation="h", marker_color=colors, text=labels,
                           textposition="outside", hovertemplate="%{y}: %{text}<extra></extra>"))
    fig.update_xaxes(showticklabels=False, range=[0, max(float(values.max()), 1) * 1.45])  # room for the labels
    fig.update_yaxes(autorange="reversed", showgrid=False)
    show(fig, title, height=420)


def tests_chart(summary: pd.DataFrame) -> None:
    bar_chart(summary["test"].map(TEST_SHORT), summary["exceptions"], summary["exceptions"].map("{:,}".format),
              "Flags by test", [BLUE if t == "main" else GREY for t in summary["type"]])


def top_vendors_chart(ranking: pd.DataFrame) -> None:
    vendors = ranking[(ranking["payee_type"] == "Vendor") & (ranking["flagged_amount"] > 0)]
    if vendors.empty:
        return
    top = vendors.nlargest(10, "flagged_amount")
    bar_chart(top["vendor"].str[:30], top["flagged_amount"], top["flagged_amount"].map(money),
              "Top 10 vendors by amount to review")


def score_chart(breakdown: pd.DataFrame) -> None:
    b = breakdown.sort_values("points", ascending=False)
    bar_chart(b["test"].map(TEST_SHORT), b["points"], b["points"].map("+{:.0f}".format), "How the score adds up")


def payments_chart(payments: pd.DataFrame) -> None:
    """Every payment to one vendor over time, with the flagged ones in orange."""
    fig = go.Figure()
    for name, rows, color in [("Not flagged", payments[payments["flags"].isna()], GREY),
                              ("Flagged", payments[payments["flags"].notna()], ORANGE)]:
        if rows.empty:
            continue
        fig.add_trace(go.Scatter(
            x=rows["date"], y=rows["amount"].abs().clip(lower=0.01), mode="markers", name=name,
            marker=dict(color=color, size=8, line=dict(color="white", width=1)),
            customdata=rows[["flags"]].fillna("").assign(amount=rows["amount"]),
            hovertemplate="<b>%{customdata[1]:$,.2f}</b><br>%{x|%d %b %Y}<br>%{customdata[0]}<extra></extra>",
        ))
    fig.update_yaxes(type="log", tickformat="$,.0f")  # log scale: small and large payments both stay visible
    show(fig, "Every payment to this vendor (log scale)", height=420)


def months_chart(months: pd.DataFrame) -> None:
    fig = go.Figure()
    for name, rows, color in [("Analysed", months[months["analysed"]], BLUE),
                              ("Left out (incomplete month)", months[~months["analysed"]], GREY)]:
        if len(rows):
            fig.add_trace(go.Bar(x=rows["month"], y=rows["rows"], name=name, marker_color=color,
                                 hovertemplate="%{x|%b %Y}: %{y:,} rows<extra></extra>"))
    fig.update_layout(barmode="overlay")
    show(fig, "Rows per month in the file", height=320)


def benford_chart(digits: pd.DataFrame) -> None:
    fig = go.Figure()
    fig.add_trace(go.Bar(x=digits["digits"], y=digits["observed"], name="This file", marker_color=BLUE,
                         hovertemplate="%{y:.2%} of amounts start with %{x}<extra></extra>"))
    fig.add_trace(go.Scatter(x=digits["digits"], y=digits["expected"], name="Expected by Benford's Law",
                             mode="lines", line=dict(color=ORANGE, width=2),
                             hovertemplate="Expected: %{y:.2%}<extra></extra>"))
    fig.update_xaxes(dtick=10)
    fig.update_yaxes(tickformat=".0%")
    show(fig, "Share of amounts by first two digits", height=360)
