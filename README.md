# Duka Sales and Agent Cleanup (PLP Data Analytics, Week 3 Assignment)

Two client engagements from a Nairobi analytics consultancy, in one repository.

1. **Duka Electronics:** explore 1,000 orders from the January to June 2026 half-year and answer the Head of Sales' questions.
2. **Mobile money agent network:** audit, clean, merge and summarise an unreliable transaction extract from five counties.

## Engagement summaries

### 1. Duka Electronics (`duka_sales_exploration.ipynb`)

The notebook loads the data with correct date parsing, documents a first-five-minutes inspection, adds the columns `revenue`, `month`, `weekday`, `is_weekend` and `price_band`, and answers Tasks 3 to 7 with the answer written under each piece of code: branch rankings, top products, weekend against weekday, best and worst month, and the Premium online orders from Nairobi and Mombasa (exported to `outputs/premium_online_coast_capital.csv`). The Excel workbook `excel/duka_branch_summary.xlsx` reproduces the branch ranking with `SUMIFS`, adds a region column with `XLOOKUP` and includes a PivotTable of revenue by branch and channel. The notebook checks that every spreadsheet total matches pandas.

### 2. Mobile money agent network (`agent_cleanup.ipynb`)

The raw extract has problems across all six data-quality dimensions: missing and "N/A" amounts, duplicate transactions, five spellings of the transaction type, mixed date formats, an agent ID missing from the register and five suspicious KES 250,000 amounts. `cleaning_pipeline.clean_agent_data(txns, agents)` fixes them with rules written in code and returns the clean table together with a cleaning log. The notebook shows the audit table, the post-merge validation, the county summary, the weekly pivot and a one-page Data Quality Report with a privacy paragraph under the Kenya Data Protection Act 2019.

#### Agent data: before and after

| Stage | Rows |
|---|---|
| Raw extract (`agent_transactions.csv`) | **612** |
| Duplicate transactions removed (by `txn_id`) | -12 |
| **Clean data (`outputs/agent_transactions_clean.csv`)** | **600** |
| Of which: amounts imputed and flagged (`amount_imputed`) | 20 |
| Of which: flagged outliers (`is_outlier`) | 40 (5 of them exactly KES 250,000) |
| Of which: unknown agent `AG099` (county set to "Unknown") | 7 |

No valid transaction was deleted: the merge is a left join, so the row count is 600 before and after it.

## Duka Executive Summary

- Nairobi generated KES 26.1M of the KES 71.8M half-year revenue (36.4%), almost double second-placed Mombasa at KES 14.0M, and the branch ranking is the same by revenue and by order count.
- Laptops earned KES 41.5M (57.9% of revenue) from only 220 orders, while Tablets sold the most units (691) but ranked second on revenue at KES 19.3M.
- Weekend orders were 27.7% of all orders and averaged KES 71,972 against KES 71,724 on weekdays, so basket size does not change with the day of the week.
- Revenue peaked in April at KES 13.5M and was lowest in June at KES 10.9M, a gap of 24.0%, and both May and June fell below the January to March average of KES 12.0M.
- The 83 Premium online orders from Nairobi and Mombasa brought in KES 10.2M, or 14.2% of total revenue, making them a clear segment for targeted promotion.

## How to regenerate the data and run the notebooks

The raw CSVs are not committed. `generate_data.py` recreates them from the fixed seeds (2026 for Duka, 44 for the agent network).

```bash
# 1. Install the libraries (Python 3.10 or newer)
pip install -r requirements.txt
pip install jupyter            # only needed to open or run the notebooks

# 2. Regenerate the raw data: duka_sales.csv, agents.csv, agent_transactions.csv
python generate_data.py

# 3. Run each notebook top to bottom
jupyter nbconvert --to notebook --execute --inplace duka_sales_exploration.ipynb
jupyter nbconvert --to notebook --execute --inplace agent_cleanup.ipynb
```

Or open each notebook in Jupyter or VS Code and choose **Restart Kernel and Run All**. Both notebooks recreate the raw CSVs by calling `generate_data.py` if they cannot find them, and both write their results to `outputs/`.

To clean a new extract with the pipeline on its own:

```python
import pandas as pd
from cleaning_pipeline import clean_agent_data

clean_df, log = clean_agent_data(pd.read_csv("agent_transactions.csv"), pd.read_csv("agents.csv"))
```

## Repository contents

| Path | What it is |
|---|---|
| `generate_data.py` | Both dataset generators, unchanged (Duka seed 2026, agent network seed 44) |
| `duka_sales_exploration.ipynb` | Engagement 1 notebook with Executive Summary, inspection, Tasks 2 to 8 |
| `excel/duka_branch_summary.xlsx` | `SUMIFS` table, `XLOOKUP` region column, PivotTable, chart |
| `outputs/premium_online_coast_capital.csv` | Premium online orders from Nairobi and Mombasa (83 rows) |
| `cleaning_pipeline.py` | `clean_agent_data(txns, agents)` returning `(clean_df, log)`, plus `audit_raw_data()` |
| `agent_cleanup.ipynb` | Engagement 2 notebook: audit, cleaning, merge, summaries, Data Quality Report |
| `outputs/agent_transactions_clean.csv` | Cleaned and merged transactions (600 rows) |
| `requirements.txt` | Python libraries used |

## Notes

- Dependencies: `pandas`, `numpy`, and `openpyxl` (the Duka notebook uses it to read the Excel workbook for the reconciliation).
- The PivotTable in the workbook refreshes when the file is opened in Excel.
- The repository holds no personal data. Raw generated files are excluded by `.gitignore`.
