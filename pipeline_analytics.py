"""
pipeline_analytics.py
----------------------
Core analytics engine for the UAC Care Pipeline project.
Import this module from the Streamlit app or a Jupyter notebook for EDA.

Expected input columns (rename your real data to match, or edit COLUMN_MAP below):
    Date, Apprehended, CBP_Custody, Transferred, HHS_Care, Discharged
"""

import numpy as np
import pandas as pd

# Maps the real HHS "Unaccompanied Alien Children Program" CSV column names
# to the standard schema used throughout this module. Edit this if HHS
# changes their column headers.
COLUMN_MAP = {
    "Children apprehended and placed in CBP custody*": "Apprehended",
    "Children in CBP custody": "CBP_Custody",
    "Children transferred out of CBP custody": "Transferred",
    "Children in HHS Care": "HHS_Care",
    "Children discharged from HHS Care": "Discharged",
}

# Columns that may contain thousands-separator commas as strings (e.g. "2,484")
NUMERIC_COLS = ["Apprehended", "CBP_Custody", "Transferred", "HHS_Care", "Discharged"]


# ---------------------------------------------------------------------------
# 1. LOAD & CLEAN
# ---------------------------------------------------------------------------
def load_data(filepath: str) -> pd.DataFrame:
    """
    Load the raw HHS CSV and normalize it:
    - Drop fully-blank trailing rows (common in HHS exports)
    - Rename columns to the standard schema via COLUMN_MAP
    - Strip thousands-separator commas from numeric columns stored as strings
    - Parse the "Month DD, YYYY" date format HHS uses (e.g. "December 21, 2025")
    """
    df = pd.read_csv(filepath)
    df = df.dropna(subset=["Date"]).copy()

    if COLUMN_MAP:
        df = df.rename(columns=COLUMN_MAP)

    for col in NUMERIC_COLS:
        if col in df.columns:
            df[col] = (
                df[col].astype(str)
                .str.replace(",", "", regex=False)
                .str.replace("*", "", regex=False)
                .str.strip()
            )
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # HHS format: "December 21, 2025". Fall back to flexible parsing if it
    # doesn't match (e.g. if a different export format is used).
    parsed = pd.to_datetime(df["Date"], format="%B %d, %Y", errors="coerce")
    if parsed.isna().any():
        parsed = parsed.fillna(pd.to_datetime(df["Date"], errors="coerce"))
    df["Date"] = parsed
    df = df.dropna(subset=["Date"])

    return df


def clean_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Standard cleaning:
    - Parse dates, sort chronologically
    - Fill missing calendar days (forward-fill stocks, zero-fill flows)
    - Coerce negative values to NaN then interpolate (data entry errors)
    - Add weekday / month / is_weekend helper columns
    """
    df = df.copy()
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values("Date").drop_duplicates(subset="Date")

    # Reindex to a continuous daily calendar so gaps are visible, not hidden
    full_range = pd.date_range(df["Date"].min(), df["Date"].max(), freq="D")
    df = df.set_index("Date").reindex(full_range)
    df.index.name = "Date"

    flow_cols = ["Apprehended", "Transferred", "Discharged"]
    stock_cols = ["CBP_Custody", "HHS_Care"]

    for col in flow_cols:
        if col in df.columns:
            df[col] = df[col].clip(lower=0)
            df[col] = df[col].fillna(0)  # no report that day -> assume 0 flow

    for col in stock_cols:
        if col in df.columns:
            df[col] = df[col].clip(lower=0)
            df[col] = df[col].ffill()  # snapshot carries forward if unreported

    df = df.reset_index()
    df["Weekday"] = df["Date"].dt.day_name()
    df["IsWeekend"] = df["Date"].dt.dayofweek >= 5
    df["Month"] = df["Date"].dt.to_period("M").astype(str)
    df["Year"] = df["Date"].dt.year
    return df


# ---------------------------------------------------------------------------
# 2. CORE KPI METRICS
# ---------------------------------------------------------------------------
def add_core_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """
    Adds the three primary ratios from the spec:
    - Transfer Efficiency Ratio   = Transferred / CBP_Custody
    - Discharge Effectiveness     = Discharged / HHS_Care
    - Pipeline Throughput Rate    = Total exits / Total entries
                                     (Transferred+Discharged) / (Apprehended+Transferred)
    All ratios are safe-divided (inf/NaN -> 0) and clipped to sane ranges for plotting.
    """
    df = df.copy()

    df["Transfer_Efficiency_Ratio"] = _safe_div(df["Transferred"], df["CBP_Custody"])
    df["Discharge_Effectiveness"] = _safe_div(df["Discharged"], df["HHS_Care"])

    total_exits = df["Transferred"] + df["Discharged"]
    total_entries = df["Apprehended"] + df["Transferred"]
    df["Pipeline_Throughput"] = _safe_div(total_exits, total_entries)

    return df


def _safe_div(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    result = numerator / denominator.replace(0, np.nan)
    return result.fillna(0).clip(lower=0, upper=5)  # cap extreme ratio spikes


# ---------------------------------------------------------------------------
# 3. BACKLOG & DELAY DETECTION
# ---------------------------------------------------------------------------
def detect_backlogs(df: pd.DataFrame, window: int = 7, imbalance_threshold: float = 0.15) -> pd.DataFrame:
    """
    Flags sustained inflow > outflow periods as backlog windows.

    Backlog_Signal = rolling(Apprehended) - rolling(Discharged)   [net accumulation]
    Backlog_Flag   = True when rolling net accumulation stays positive
                     and exceeds `imbalance_threshold` fraction of rolling inflow
                     for the whole window (sustained, not a one-day blip).
    """
    df = df.copy()
    roll_in = df["Apprehended"].rolling(window, min_periods=1).sum()
    roll_out = df["Discharged"].rolling(window, min_periods=1).sum()

    df["Backlog_Signal"] = roll_in - roll_out
    df["Backlog_Ratio"] = _safe_div(df["Backlog_Signal"], roll_in)
    df["Backlog_Flag"] = df["Backlog_Ratio"] > imbalance_threshold

    return df


def summarize_backlog_periods(df: pd.DataFrame) -> pd.DataFrame:
    """Collapses consecutive Backlog_Flag=True days into discrete backlog episodes."""
    flagged = df["Backlog_Flag"].astype(int)
    group_id = (flagged.diff() != 0).cumsum()
    episodes = (
        df.assign(group_id=group_id)
        .groupby("group_id")
        .agg(start_date=("Date", "min"), end_date=("Date", "max"),
             flagged=("Backlog_Flag", "first"),
             duration_days=("Date", "count"),
             total_backlog=("Backlog_Signal", "sum"))
        .query("flagged == True and duration_days >= 3")  # ignore 1-2 day noise
        .drop(columns="flagged")
        .reset_index(drop=True)
    )
    return episodes


# ---------------------------------------------------------------------------
# 4. TEMPORAL & PATTERN ANALYSIS
# ---------------------------------------------------------------------------
def weekday_vs_weekend(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("IsWeekend")[["Transfer_Efficiency_Ratio", "Discharge_Effectiveness"]]
        .mean()
        .rename(index={False: "Weekday", True: "Weekend"})
    )


def monthly_trends(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("Month")[["Apprehended", "Transferred", "Discharged",
                              "Transfer_Efficiency_Ratio", "Discharge_Effectiveness",
                              "Pipeline_Throughput"]]
        .mean()
        .reset_index()
    )


def stagnation_periods(df: pd.DataFrame, threshold: float = 0.02, min_days: int = 5) -> pd.DataFrame:
    """Finds stretches where Discharge_Effectiveness stays below `threshold` for `min_days`+."""
    low = df["Discharge_Effectiveness"] < threshold
    group_id = (low != low.shift()).cumsum()
    periods = (
        df.assign(group_id=group_id, low=low)
        .groupby("group_id")
        .agg(start_date=("Date", "min"), end_date=("Date", "max"),
             low=("low", "first"), duration_days=("Date", "count"))
        .query("low == True and duration_days >= @min_days")
        .drop(columns="low")
        .reset_index(drop=True)
    )
    return periods


# ---------------------------------------------------------------------------
# 5. OUTCOME STABILITY ANALYSIS
# ---------------------------------------------------------------------------
def outcome_stability(df: pd.DataFrame, window: int = 30) -> pd.DataFrame:
    """
    Rolling coefficient of variation (CV = std/mean) on Discharge_Effectiveness.
    Lower CV = more stable/consistent placement outcomes.
    Also flags sudden drops (>40% decline vs prior rolling mean).
    """
    df = df.copy()
    roll_mean = df["Discharge_Effectiveness"].rolling(window, min_periods=5).mean()
    roll_std = df["Discharge_Effectiveness"].rolling(window, min_periods=5).std()
    df["Outcome_Stability_Score"] = 1 - _safe_div(roll_std, roll_mean)  # closer to 1 = more stable
    df["Sudden_Drop_Flag"] = df["Discharge_Effectiveness"] < (roll_mean.shift(1) * 0.6)
    return df


# ---------------------------------------------------------------------------
# 6. ONE-CALL PIPELINE (used by the Streamlit app)
# ---------------------------------------------------------------------------
def run_full_pipeline(filepath: str) -> pd.DataFrame:
    df = load_data(filepath)
    df = clean_data(df)
    df = add_core_metrics(df)
    df = detect_backlogs(df)
    df = outcome_stability(df)
    return df


if __name__ == "__main__":
    result = run_full_pipeline("uac_sample_data.csv")
    print(result[["Date", "Transfer_Efficiency_Ratio", "Discharge_Effectiveness",
                   "Pipeline_Throughput", "Backlog_Flag", "Outcome_Stability_Score"]].tail(10))
    print("\nBacklog episodes detected:")
    print(summarize_backlog_periods(result))
