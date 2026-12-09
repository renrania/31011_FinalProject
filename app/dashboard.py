import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))

from review_budget import rank_within_step, select_for_review, budget_summary  # noqa: E402

DATA_DIR = Path(os.environ.get("DASHBOARD_DATA_DIR", ROOT / "reports" / "dashboard"))
HOLDOUT_FILE = DATA_DIR / "holdout_scores_all_models.csv"
UNKNOWN_FILE = DATA_DIR / "unknown_scores.csv"
METADATA_FILE = DATA_DIR / "run_metadata.json"

DEFAULT_MODEL = "Random Forest"
DEFAULT_COMPARE = "Baseline LR"

# Chart colors: illicit outcomes in crimson, everything else muted.
ILLICIT = "#B3263E"
MISSED = "#E8B4BC"
FALSE_ALERT = "#8A96A3"
COMPARE = "#5B7083"
BUDGET_LINE = "#C98A0B"

CURVE_BUDGETS = np.round(np.arange(0.01, 0.2001, 0.005), 3)


st.set_page_config(page_title="Transaction review budget", layout="wide")


# ---------- Data loading (cache refreshes when a file changes) ----------

def file_version(path: Path):
    return path.stat().st_mtime if path.exists() else None


@st.cache_data(show_spinner="Loading scores...")
def load_holdout(path: str, version: float) -> pd.DataFrame:
    scores = pd.read_csv(path)
    ranked = [
        rank_within_step(group.drop(columns="model")).assign(model=name)
        for name, group in scores.groupby("model", sort=False)
    ]
    return pd.concat(ranked, ignore_index=True)


@st.cache_data
def load_unknown(path: str, version: float) -> pd.DataFrame:
    return pd.read_csv(path)


@st.cache_data
def load_metadata(path: str, version: float) -> dict:
    with open(path) as f:
        return json.load(f)


missing = [p.name for p in (HOLDOUT_FILE, UNKNOWN_FILE, METADATA_FILE) if not p.exists()]
if missing:
    st.error(
        f"Dashboard data not found in `{DATA_DIR.relative_to(ROOT) if DATA_DIR.is_relative_to(ROOT) else DATA_DIR}`: "
        + ", ".join(missing)
        + ". Run `python Scripts/export_dashboard_data.py` to create it."
    )
    st.stop()

holdout = load_holdout(str(HOLDOUT_FILE), file_version(HOLDOUT_FILE))
unknown = load_unknown(str(UNKNOWN_FILE), file_version(UNKNOWN_FILE))
meta = load_metadata(str(METADATA_FILE), file_version(METADATA_FILE))

models = list(holdout["model"].unique())


# ---------- Sidebar controls ----------

with st.sidebar:
    st.header("Settings")

    budget_pct = st.slider(
        "Review budget (% of each time step)",
        min_value=1.0, max_value=20.0, value=5.0, step=0.5,
        help="The team reviews the highest-scored transactions in each time step, "
             "up to this share of that step's transactions (rounded up).",
    )
    budget = budget_pct / 100

    model = st.selectbox(
        "Model", models,
        index=models.index(DEFAULT_MODEL) if DEFAULT_MODEL in models else 0,
    )
    others = [m for m in models if m != model]
    compare = st.selectbox(
        "Compare with", others,
        index=others.index(DEFAULT_COMPARE) if DEFAULT_COMPARE in others else 0,
    )

    step_min, step_max = int(holdout["time_step"].min()), int(holdout["time_step"].max())
    steps = st.slider("Time steps", step_min, step_max, (step_min, step_max))

    st.divider()
    if st.button("Reload data"):
        st.cache_data.clear()
        st.rerun()


def in_steps(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["time_step"].between(*steps)]


def model_rows(name: str) -> pd.DataFrame:
    return in_steps(holdout[holdout["model"] == name])


current = model_rows(model)
baseline = model_rows(compare)
s_now = budget_summary(current, budget)
s_cmp = budget_summary(baseline, budget)


# ---------- Header ----------

st.title("Transaction review budget")

run_time = meta.get("run_timestamp_utc", "unknown time").replace("T", " ").replace("+00:00", " UTC")
st.caption(f"Data from the pipeline run at {run_time}, commit {meta.get('git_commit', 'unknown')}.")

consistency = meta.get("consistency_with_final_report", {})
if consistency.get("status") not in (None, "match"):
    st.warning(
        "This data does not exactly match the final report "
        f"({consistency.get('status')}: {consistency.get('reason', consistency.get('max_abs_score_diff', ''))}). "
        "Numbers here may differ slightly from the written report."
    )

diff = s_now["Illicit Found"] - s_cmp["Illicit Found"]
st.markdown(
    f"#### Reviewing {budget_pct:g}% of each time step means checking "
    f"{s_now['Transactions Reviewed']:,} transactions. {model} catches "
    f"{s_now['Illicit Found']:,} of {s_now['Illicit Found'] + s_now['Illicit Missed']:,} "
    f"illicit ones ({s_now['Recall']:.0%}), {abs(diff):,} {'more' if diff >= 0 else 'fewer'} "
    f"than {compare}."
)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Transactions reviewed", f"{s_now['Transactions Reviewed']:,}")
c2.metric("Illicit found", f"{s_now['Illicit Found']:,}",
          delta=f"{s_now['Illicit Found'] - s_cmp['Illicit Found']:+,}")
c3.metric("False alerts", f"{s_now['Licit Reviewed']:,}",
          delta=f"{s_now['Licit Reviewed'] - s_cmp['Licit Reviewed']:+,}", delta_color="inverse")
c4.metric("Precision", f"{s_now['Precision']:.1%}",
          delta=f"{(s_now['Precision'] - s_cmp['Precision']) * 100:+.1f} pts")
c5.metric("Recall", f"{s_now['Recall']:.1%}",
          delta=f"{(s_now['Recall'] - s_cmp['Recall']) * 100:+.1f} pts")
st.caption(f"Changes are compared with {compare} at the same budget, "
           f"time steps {steps[0]}–{steps[1]}, labeled holdout transactions.")


tab_queue, tab_budget, tab_time, tab_models = st.tabs(
    ["Review queue", "Choosing a budget", "Over time", "Model comparison"]
)


# ---------- Review queue ----------

with tab_queue:
    source = st.radio(
        "Transactions",
        ["New (unlabeled) transactions", "Labeled holdout transactions"],
        horizontal=True,
        help="Unlabeled transactions are what the team would actually review. "
             "Labeled ones show whether each pick was really illicit.",
    )

    if source.startswith("New"):
        queue_all = in_steps(unknown)
        queue = queue_all[select_for_review(queue_all, budget)]
        st.write(
            f"{len(queue):,} of {len(queue_all):,} unlabeled transactions selected, "
            f"scored by {meta.get('final_model', 'the final model')}."
        )
        if model != meta.get("final_model", model):
            st.info(f"Unlabeled transactions are only scored by {meta.get('final_model')}, "
                    f"so this list does not change with the Model setting.")
        columns = ["tx_id", "time_step", "rank_within_step", "illicit_score"]
    else:
        queue = current[select_for_review(current, budget)].copy()
        queue["outcome"] = np.where(queue["actual_illicit"] == 1, "Illicit", "Licit (false alert)")
        st.write(f"{len(queue):,} labeled transactions selected by {model}.")
        columns = ["tx_id", "time_step", "rank_within_step", "illicit_score", "outcome"]

    st.dataframe(
        queue[columns],
        hide_index=True,
        width="stretch",
        column_config={
            "tx_id": st.column_config.TextColumn("Transaction ID"),
            "time_step": st.column_config.NumberColumn("Time step"),
            "rank_within_step": st.column_config.NumberColumn("Rank in step"),
            "illicit_score": st.column_config.ProgressColumn(
                "Risk score", min_value=0.0, max_value=1.0, format="%.3f"),
            "outcome": st.column_config.TextColumn("Outcome"),
        },
    )

    st.download_button(
        "Download this list (CSV)",
        queue[columns].to_csv(index=False).encode(),
        file_name=f"review_queue_{budget_pct:g}pct_steps{steps[0]}-{steps[1]}.csv",
        mime="text/csv",
    )


# ---------- Budget trade-off ----------

@st.cache_data
def budget_curve(name: str, step_range: tuple, version: float) -> pd.DataFrame:
    rows = holdout[(holdout["model"] == name) & holdout["time_step"].between(*step_range)]
    return pd.DataFrame([budget_summary(rows, b) for b in CURVE_BUDGETS])


with tab_budget:
    version = file_version(HOLDOUT_FILE)
    curve_now = budget_curve(model, steps, version)
    curve_cmp = budget_curve(compare, steps, version)
    x = curve_now["Review Budget"] * 100

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=curve_now["Recall"], name=f"{model}: share of illicit found",
                             line=dict(color=ILLICIT, width=3)))
    fig.add_trace(go.Scatter(x=x, y=curve_now["Precision"], name=f"{model}: share of reviews that are illicit",
                             line=dict(color=ILLICIT, width=2, dash="dot")))
    fig.add_trace(go.Scatter(x=x, y=curve_cmp["Recall"], name=f"{compare}: share of illicit found",
                             line=dict(color=COMPARE, width=2)))
    fig.add_trace(go.Scatter(x=x, y=curve_cmp["Precision"], name=f"{compare}: share of reviews that are illicit",
                             line=dict(color=COMPARE, width=1.5, dash="dot")))
    fig.add_vline(x=budget_pct, line=dict(color=BUDGET_LINE, width=2),
                  annotation_text=f"{budget_pct:g}%", annotation_position="top")
    fig.update_layout(
        xaxis_title="Review budget (% of each time step)",
        yaxis=dict(title=None, tickformat=".0%", range=[0, 1]),
        legend=dict(orientation="h", y=-0.25),
        height=460, margin=dict(t=30),
    )
    st.plotly_chart(fig, width="stretch", theme="streamlit")

    # What one more percentage point of budget buys
    next_budget = min(budget + 0.01, 0.20)
    if next_budget > budget:
        s_next = budget_summary(current, next_budget)
        extra_reviews = s_next["Transactions Reviewed"] - s_now["Transactions Reviewed"]
        extra_found = s_next["Illicit Found"] - s_now["Illicit Found"]
        if extra_reviews:
            st.write(
                f"Going from {budget_pct:g}% to {next_budget * 100:g}% adds {extra_reviews:,} reviews "
                f"and finds {extra_found:,} more illicit transactions "
                f"({extra_found / extra_reviews:.0%} of the extra reviews)."
            )


# ---------- Over time ----------

with tab_time:
    per_step = []
    for step, rows in current.groupby("time_step"):
        s = budget_summary(rows, budget)
        s["time_step"] = step
        s["prevalence"] = rows["actual_illicit"].mean()
        per_step.append(s)
    per_step = pd.DataFrame(per_step)

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=per_step["time_step"], y=per_step["Illicit Found"],
                         name="Illicit found", marker_color=ILLICIT))
    fig.add_trace(go.Bar(x=per_step["time_step"], y=per_step["Illicit Missed"],
                         name="Illicit missed", marker_color=MISSED))
    fig.add_trace(go.Scatter(x=per_step["time_step"], y=per_step["Precision"],
                             name="Share of reviews that are illicit", mode="lines+markers",
                             line=dict(color=FALSE_ALERT, width=2)), secondary_y=True)
    fig.update_layout(barmode="stack", height=460, margin=dict(t=30),
                      legend=dict(orientation="h", y=-0.2),
                      xaxis=dict(title="Time step", dtick=1))
    fig.update_yaxes(title_text="Illicit transactions", secondary_y=False)
    fig.update_yaxes(title_text=None, tickformat=".0%", range=[0, 1.05],
                     tickvals=[0, 0.2, 0.4, 0.6, 0.8, 1.0], showgrid=False, secondary_y=True)
    st.plotly_chart(fig, width="stretch", theme="streamlit")

    st.write(
        "Each time step gets its own budget, so a step with few illicit transactions can "
        "fill most of its reviews with false alerts. Share of illicit transactions per step "
        f"ranges from {per_step['prevalence'].min():.1%} to {per_step['prevalence'].max():.1%} "
        f"in steps {steps[0]}–{steps[1]}."
    )


# ---------- Model comparison ----------

with tab_models:
    table = []
    for name in models:
        s = budget_summary(model_rows(name), budget)
        table.append({
            "Model": name,
            "Reviewed": s["Transactions Reviewed"],
            "Illicit found": s["Illicit Found"],
            "False alerts": s["Licit Reviewed"],
            "Precision (%)": s["Precision"] * 100,
            "Recall (%)": s["Recall"] * 100,
            "Lift": s["Lift"],
        })
    table = pd.DataFrame(table).sort_values("Illicit found", ascending=False)

    st.write(f"All models at a {budget_pct:g}% budget, time steps {steps[0]}–{steps[1]}.")
    st.dataframe(
        table, hide_index=True, width="stretch",
        column_config={
            "Precision (%)": st.column_config.NumberColumn(format="%.1f"),
            "Recall (%)": st.column_config.NumberColumn(format="%.1f"),
            "Lift": st.column_config.NumberColumn(format="%.2f"),
        },
    )
    st.caption("Lift is precision divided by the overall share of illicit transactions: "
               "how many times better than reviewing at random.")
