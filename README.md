# UAC Care Pipeline Analytics

Process-efficiency analytics and Streamlit dashboard for the Unaccompanied
Children (UAC) care pipeline: CBP custody → HHS care → sponsor placement.

## Files

| File | Purpose |
|---|---|
| `pipeline_analytics.py` | Core engine: cleaning, KPIs, backlog detection, temporal & stability analysis |
| `app.py` | Streamlit dashboard (4 modules: flow viz, efficiency panels, bottleneck detection, outcome trends) |
| `HHS_Unaccompanied_Alien_Children_Program.csv` | **Your real dataset** — bundled as the default data source |
| `generate_sample_data.py` | Optional: creates synthetic test data with a built-in backlog period, for experimentation |
| `uac_sample_data.csv` | Synthetic sample dataset (not used by default anymore — real data is) |
| `requirements.txt` | Python dependencies |

## Notes on the real HHS dataset

- Raw HHS export uses column names like `"Children apprehended and placed in CBP custody*"`,
  a `"Month DD, YYYY"` date format, and thousands-separator commas in some numeric
  cells (e.g. `"2,484"`). `pipeline_analytics.py` already handles all of this via
  `COLUMN_MAP` and the cleaning logic in `load_data()` / `clean_data()` — no manual
  pre-processing needed.
- HHS only reports on ~720 of the ~1,075 calendar days in the Jan 2023–Dec 2025
  range (gaps around weekends/holidays are common). `clean_data()` fills those gaps:
  flow columns (Apprehended, Transferred, Discharged) get 0 for unreported days,
  stock columns (CBP_Custody, HHS_Care) carry forward the last known value. This
  means efficiency ratios will show 0 on unreported days — expected, not a bug.
- On this real data, the pipeline already detects backlog episodes, including a
  23-day sustained backlog around March–April 2025 — worth investigating first
  for your paper's findings section.

## Setup (run locally)

```bash
pip install -r requirements.txt
python generate_sample_data.py   # optional, sample CSV is already included
streamlit run app.py
```

Then open the local URL Streamlit prints (usually `http://localhost:8501`).

## Using your real dataset

1. Make sure your CSV has these column names (rename if needed):
   `Date, Apprehended, CBP_Custody, Transferred, HHS_Care, Discharged`
   - If your real column names differ, edit `COLUMN_MAP` at the top of
     `pipeline_analytics.py` instead of renaming the raw file — e.g.:
     ```python
     COLUMN_MAP = {
         "date_reported": "Date",
         "children_apprehended": "Apprehended",
         "children_in_cbp_custody": "CBP_Custody",
         "children_transferred": "Transferred",
         "children_in_hhs_care": "HHS_Care",
         "children_discharged": "Discharged",
     }
     ```
2. In the running dashboard, use the **"Upload your dataset (CSV)"** button
   in the sidebar — no code changes needed for the swap itself.
3. Re-run `pipeline_analytics.py` standalone (`python pipeline_analytics.py`)
   any time to sanity-check cleaning/metrics on the new file before opening
   the dashboard.

## What each KPI means

- **Transfer Efficiency Ratio** = Transferred ÷ CBP Custody — how fast kids move out of CBP.
- **Discharge Effectiveness** = Discharged ÷ HHS Care — how fast kids are placed with sponsors.
- **Pipeline Throughput** = Total exits ÷ Total entries — whether the system is keeping pace with inflow.
- **Backlog Ratio / Flag** = rolling net accumulation (inflow − outflow) as a share of inflow; sustained periods above the sidebar threshold are flagged as backlog episodes.
- **Outcome Stability Score** = 1 − (rolling std ÷ rolling mean) of Discharge Effectiveness; closer to 1 = more consistent placement outcomes. Sudden-drop flags catch >40% declines vs. the prior rolling average.

## Next steps for the full deliverable set

1. Use `pipeline_analytics.py` output + the dashboard charts as the basis for
   the **EDA section** of your research paper.
2. Pull out the backlog episode table and stability chart for the
   **executive summary** (these are the two most policy-relevant outputs).
3. Add year-over-year comparison once you have 2+ years of real data — the
   `Year` column is already generated for this.
