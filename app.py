"""
app.py
------
Streamlit dashboard for the UAC Care Pipeline Analytics project.

Run with:
    streamlit run app.py
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from pipeline_analytics import (
    run_full_pipeline,
    summarize_backlog_periods,
    weekday_vs_weekend,
    monthly_trends,
    stagnation_periods,
)

st.set_page_config(page_title="UAC Care Pipeline Analytics", layout="wide")

# ---------------------------------------------------------------------------
# SIDEBAR: DATA SOURCE + FILTERS
# ---------------------------------------------------------------------------
st.sidebar.title("UAC Pipeline Dashboard")

uploaded_file = st.sidebar.file_uploader("Upload your dataset (CSV)", type=["csv"])
data_path = uploaded_file if uploaded_file is not None else "HHS_Unaccompanied_Alien_Children_Program.csv"

if uploaded_file is None:
    st.sidebar.info("Using bundled HHS dataset. Upload a different CSV to replace it.")

df = run_full_pipeline(data_path)

min_date, max_date = df["Date"].min().date(), df["Date"].max().date()
date_range = st.sidebar.date_input(
    "Date range", value=(min_date, max_date), min_value=min_date, max_value=max_date
)
if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = date_range
else:
    start_date, end_date = min_date, max_date

mask = (df["Date"].dt.date >= start_date) & (df["Date"].dt.date <= end_date)
fdf = df.loc[mask].copy()

st.sidebar.markdown("---")
st.sidebar.subheader("Metric toggles")
show_transfer = st.sidebar.checkbox("Transfer Efficiency Ratio", value=True)
show_discharge = st.sidebar.checkbox("Discharge Effectiveness", value=True)
show_throughput = st.sidebar.checkbox("Pipeline Throughput", value=True)

st.sidebar.markdown("---")
st.sidebar.subheader("Alert thresholds")
backlog_alert_ratio = st.sidebar.slider("Backlog alert ratio", 0.05, 0.5, 0.15, 0.01)
stability_alert = st.sidebar.slider("Low stability alert (below)", 0.0, 1.0, 0.4, 0.05)

# ---------------------------------------------------------------------------
# HEADER + KPI SUMMARY CARDS
# ---------------------------------------------------------------------------
st.title("Unaccompanied Children (UAC) Care Pipeline — Process Efficiency Analytics")
st.caption("CBP Custody → HHS Care → Sponsor Placement | Flow & bottleneck analysis")

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Avg Transfer Efficiency", f"{fdf['Transfer_Efficiency_Ratio'].mean():.2f}")
k2.metric("Avg Discharge Effectiveness", f"{fdf['Discharge_Effectiveness'].mean():.2f}")
k3.metric("Avg Pipeline Throughput", f"{fdf['Pipeline_Throughput'].mean():.2f}")
active_backlog_days = int(fdf["Backlog_Flag"].sum())
k4.metric("Backlog-Flagged Days", active_backlog_days)
k5.metric("Avg Outcome Stability", f"{fdf['Outcome_Stability_Score'].mean():.2f}")

st.markdown("---")

# ---------------------------------------------------------------------------
# MODULE 1: CARE PIPELINE FLOW VISUALIZATION
# ---------------------------------------------------------------------------
st.header("1. Care Pipeline Flow")
c1, c2 = st.columns([2, 1])

with c1:
    flow_fig = go.Figure()
    flow_fig.add_trace(go.Scatter(x=fdf["Date"], y=fdf["CBP_Custody"], name="CBP Custody (stock)", fill="tozeroy"))
    flow_fig.add_trace(go.Scatter(x=fdf["Date"], y=fdf["HHS_Care"], name="HHS Care (stock)", fill="tozeroy"))
    flow_fig.update_layout(title="Active Custody Load Over Time", height=420)
    st.plotly_chart(flow_fig, use_container_width=True)

with c2:
    latest = fdf.iloc[-1]
    stage_fig = go.Figure(go.Funnel(
        y=["Apprehended (in)", "CBP Custody", "Transferred", "HHS Care", "Discharged (out)"],
        x=[fdf["Apprehended"].sum(), latest["CBP_Custody"], fdf["Transferred"].sum(),
           latest["HHS_Care"], fdf["Discharged"].sum()],
    ))
    stage_fig.update_layout(title="Cumulative Flow (selected range)", height=420)
    st.plotly_chart(stage_fig, use_container_width=True)

# ---------------------------------------------------------------------------
# MODULE 2: TRANSFER & DISCHARGE EFFICIENCY PANELS
# ---------------------------------------------------------------------------
st.header("2. Transfer & Discharge Efficiency")

metric_cols = []
if show_transfer:
    metric_cols.append("Transfer_Efficiency_Ratio")
if show_discharge:
    metric_cols.append("Discharge_Effectiveness")
if show_throughput:
    metric_cols.append("Pipeline_Throughput")

if metric_cols:
    eff_fig = px.line(fdf, x="Date", y=metric_cols, title="Efficiency Ratios Over Time")
    eff_fig.update_layout(height=420)
    st.plotly_chart(eff_fig, use_container_width=True)
else:
    st.info("Enable at least one metric toggle in the sidebar to see this chart.")

wv = weekday_vs_weekend(fdf)
st.subheader("Weekday vs Weekend Performance")
st.bar_chart(wv)

# ---------------------------------------------------------------------------
# MODULE 3: BOTTLENECK DETECTION
# ---------------------------------------------------------------------------
st.header("3. Bottleneck & Backlog Detection")

backlog_fig = go.Figure()
backlog_fig.add_trace(go.Scatter(x=fdf["Date"], y=fdf["Backlog_Ratio"], name="Backlog Ratio"))
backlog_fig.add_hline(y=backlog_alert_ratio, line_dash="dash", line_color="red",
                       annotation_text="Alert threshold")
flagged = fdf[fdf["Backlog_Flag"]]
backlog_fig.add_trace(go.Scatter(x=flagged["Date"], y=flagged["Backlog_Ratio"], mode="markers",
                                  name="Flagged", marker=dict(color="red", size=6)))
backlog_fig.update_layout(title="Backlog Ratio (rolling net accumulation)", height=380)
st.plotly_chart(backlog_fig, use_container_width=True)

episodes = summarize_backlog_periods(fdf)
st.subheader("Detected Backlog Episodes (3+ consecutive flagged days)")
if len(episodes):
    st.dataframe(episodes, use_container_width=True)
else:
    st.success("No sustained backlog episodes detected in this date range.")

# ---------------------------------------------------------------------------
# MODULE 4: OUTCOME TREND & STABILITY ANALYSIS
# ---------------------------------------------------------------------------
st.header("4. Outcome Trend & Stability Analysis")

stab_fig = go.Figure()
stab_fig.add_trace(go.Scatter(x=fdf["Date"], y=fdf["Outcome_Stability_Score"], name="Stability Score"))
stab_fig.add_hline(y=stability_alert, line_dash="dash", line_color="orange",
                    annotation_text="Low stability alert")
stab_fig.update_layout(title="Outcome Stability Score (rolling, 1 = most stable)", height=380)
st.plotly_chart(stab_fig, use_container_width=True)

drops = fdf[fdf["Sudden_Drop_Flag"]]
st.write(f"**Sudden drop days flagged:** {len(drops)}")
if len(drops):
    st.dataframe(drops[["Date", "Discharge_Effectiveness", "Outcome_Stability_Score"]],
                 use_container_width=True)

st.subheader("Monthly Trends")
mt = monthly_trends(fdf)
mt_fig = px.line(mt, x="Month", y=["Apprehended", "Transferred", "Discharged"],
                  title="Monthly Average Volumes")
st.plotly_chart(mt_fig, use_container_width=True)

st.subheader("Prolonged Stagnation Periods (Discharge Effectiveness)")
stag = stagnation_periods(fdf)
if len(stag):
    st.dataframe(stag, use_container_width=True)
else:
    st.success("No prolonged stagnation periods detected in this date range.")

# ---------------------------------------------------------------------------
# RAW DATA
# ---------------------------------------------------------------------------
with st.expander("View underlying data"):
    st.dataframe(fdf, use_container_width=True)
