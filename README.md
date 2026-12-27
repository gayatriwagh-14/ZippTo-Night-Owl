# ZippTo Night Owl – Business Performance & Profitability Analysis

An end-to-end analytics project for the India AI Open Round 2 Data Analyst challenge. It evaluates whether ZippTo's midnight-to-4 AM grocery delivery operation is profitable, using the supplied 16-week order data and the official definitions in `questions.md`.

## Business problem and objectives

ZippTo launched 00:00–04:00 IST delivery in four cities and waived delivery fees for a randomly assigned half of users. This project measures order economics, customer behavior, delivery quality, refunds, and the free-delivery experiment without presuming whether night operations make or lose money.

The analysis answers all 12 challenge questions, including net GMV by city, night/day contribution margin, repeat rate, refund rates, and night orders per assigned experiment user.

## Technologies

Python, Pandas, NumPy, Matplotlib, Seaborn, Plotly, Streamlit, SQLite, Jupyter, and ReportLab.

## Dataset

Original inputs are preserved at the repository root and mirrored under `data/raw/`:

- `orders.csv` – order, delivery, time, pricing, status, and test-order fields (340,249 rows).
- `customers.csv`, `stores.csv`, `riders.csv` – supporting dimensions.
- `experiment_assignment.csv` – user-level randomized group.
- `cost_rider_by_hour.csv`, `cost_sheet.json` – rider and contribution-cost inputs.
- `questions.md` – official business definitions/questions.

The cleaning pipeline converts `legacy_pos` timestamps from UTC to IST and treats naive `app` timestamps as already in IST. Refund rows are linked to delivered orders through the `-R` suffix, and are attributed to the parent order's city, date, and day/night segment.

## Project structure

```text
data/raw/                   Preserved source input copies
data/processed/             Reserved for derived files
notebooks/analysis.ipynb     Guided analysis entry point
src/data_cleaning.py         Input profiling, cleaning, IST conversion
src/calculations.py          Reusable KPI and contribution calculations
src/analysis.py              End-to-end analysis, outputs, and SQLite build
src/generate_report.py       PDF report generator
src/validate_sql.py          SQL/Python result reconciliation
dashboard/app.py             Interactive Streamlit dashboard
sql/analysis_queries.sql     Commented SQLite queries for all 12 questions
reports/answers.csv          Final 12-answer table
reports/final_report.pdf     Generated report
outputs/charts/              Report visualizations
outputs/cleaned_data/        Cleaned extracts, metrics, and SQLite database
```

## Setup

Python 3.10 or later is recommended.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Run the analysis and build the report

Run these commands from the repository root:

```powershell
python -m src.analysis
python -m src.validate_sql
python -m src.generate_report
```

The analysis writes the answer table, cleaned CSVs, data-quality audit, KPI JSON, SQLite database, and static charts. The SQL validation command checks the 12 SQL result sets against the Python calculations and stops with an error if they disagree.

## Launch the dashboard

```powershell
streamlit run dashboard/app.py
```

Use the sidebar to filter city, date range, night/day, and experiment group. The dashboard reads the repository's real raw dataset and uses the same cleaning and calculation functions as the report; no demo or placeholder findings are included.

## Key findings

Computed from the supplied data by this project's Python pipeline:

- 316,981 delivered orders remain after duplicate and test-order cleaning.
- Since launch, 16.89% of delivered orders were placed at night.
- Night contribution is **-INR 24.36 per order**, while day contribution is **INR 94.88 per order** after applying the supplied cost model and all enabled-store nights.
- Hyderabad has the lowest city-level night contribution at **-INR 54.67 per night order**.
- The night repeat rate is 85.72%.
- Free-delivery users placed 0.7467 night orders per assigned user versus 0.6501 for control, an observed lift of 14.85%.
- The pipeline removed 3,702 duplicate rows and identified 102,224 raw UTC-stamped timestamps.
- The raw orders file has 917 customer IDs without a customer-dimension match; all 917 are flagged test orders and are excluded during cleaning.

See `reports/answers.csv` for the full twelve answers and `reports/final_report.pdf` for context, calculations, limitations, and recommendations.

## Screenshots and report

- Add screenshots of the deployed dashboard to a `screenshots/` directory and link them here after deployment.
- The generated PDF is `reports/final_report.pdf`.
- To share the PDF, commit it to a public GitHub repository and link to `https://github.com/<user>/<repository>/blob/main/reports/final_report.pdf` (or use the GitHub raw/download URL).

## Deployment to Streamlit Community Cloud

1. On GitHub, create an empty repository (do not initialize it with another README).
2. From this project root, initialize Git and push the source:

   ```powershell
   git init
   git add .
   git commit -m "Build ZippTo Night Owl analytics project"
   git branch -M main
   git remote add origin https://github.com/<GITHUB-USERNAME>/<REPOSITORY-NAME>.git
   git push -u origin main
   ```

   Replace the two angle-bracket placeholders with the actual GitHub username and repository name. Review staged files before pushing; never include credentials. `outputs/cleaned_data/` is intentionally excluded because it is regenerated from the included raw inputs.
3. Visit [Streamlit Community Cloud](https://share.streamlit.io/) and sign in with GitHub.
4. Choose **Create app**, select the repository and `main` branch, and enter `dashboard/app.py` as the app file. Deploy using the default Python environment; dependencies are declared in `requirements.txt`.
5. After a successful deployment, copy the public app URL shown in the Streamlit app settings. The URL is not available until you deploy from your GitHub account.
6. To share the PDF, commit `reports/final_report.pdf` and link to `https://github.com/<GITHUB-USERNAME>/<REPOSITORY-NAME>/blob/main/reports/final_report.pdf`. GitHub serves the PDF in-browser; use the **Download** button or the repository's raw-file URL for direct download.

This repository has not been uploaded or deployed by this project script. Public hosting requires a GitHub repository and deployment performed by the owner.

## Calculation notes and limitations

- Night means local IST clock hours 00, 01, 02, and 03. 04:00 is day.
- Since launch begins at 2026-09-28 00:00 IST.
- Only unique, non-test, delivered orders form the order denominator.
- Net revenue is `22% * (GMV - discount + linked negative refund GMV) + delivery fee`.
- Rider cost uses the order's IST hour; packaging is INR 7 per delivered order.
- Night store cost is INR 2,300 for every night-enabled store for every calendar night in the analysis window. Unoccupied store-nights remain costs and are included in night contribution margin.
- On-time percentage excludes rows without an observed delivered-minutes value; those exclusions are reported.
- Experiment order frequency is divided by all assigned users in each group, including users with no night orders. It is an observed comparison, not a causal significance test.
