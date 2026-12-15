# Policy Analytics Dashboard

An end-to-end insurance **Policy Analytics** solution built with **Python (Pandas)**, **PostgreSQL**, and **Power BI**. The pipeline ingests raw policy & claims records, enforces data quality rules via a star-schema ETL pipeline, loads normalized dimension and fact tables into PostgreSQL for SQL-driven risk and retention analysis, and feeds an interactive 4-page Power BI executive dashboard.

---

## Problem Statement

Insurance underwriting, regional leadership, and retention teams often struggle with fragmented policy and claims spreadsheets that make it difficult to answer core business questions:
- Which **policy lines** and **regions** generate the highest gross premium versus settled claim losses (**Claim Ratio %**)?
- How do **monthly issuance and claim trends** evolve over time, including rolling 3-month loss performance?
- What is the **policy renewal rate** across customer segments, and how severely do rejected claims accelerate customer churn?
- Which **agents** deliver high premium volume while maintaining low claim ratios and strong renewals?

This project solves these challenges with a reproducible data pipeline, production-grade PostgreSQL analytical queries, and a Power BI semantic model.

---

## Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Data Generation & ETL** | Python 3.12, Pandas, NumPy | Synthetic 5,500+ policy generator, deduplication, validation, feature engineering |
| **Database & SQL Analytics** | PostgreSQL, SQLAlchemy, `psycopg2` | Star-schema DDL, constraints, indexes, views, CTEs, JOINs, window functions |
| **Business Intelligence** | Power BI Desktop, DAX | Star-schema data model, time-intelligence & risk DAX measures, 4-page report |

---

## Architecture

```text
┌─────────────────────────────┐
│  src/generate_dataset.py    │
│  (5,585 raw policy records  │
│   with controlled anomalies)│
└──────────────┬──────────────┘
               │
               ▼
┌─────────────────────────────┐     --export-only     ┌──────────────────────────────┐
│     src/etl_pipeline.py     ├──────────────────────►│   powerbi/exports/*.csv      │
│  • Standardize & deduplicate│                       │  • fact_policies.csv         │
│  • Impute & validate rules  │                       │  • dim_customers.csv         │
│  • Compute renewal & ratios │                       │  • dim_agents.csv            │
└──────────────┬──────────────┘                       │  • dim_date.csv              │
               │                                      │  • kpi_*_summary.csv         │
               ▼                                      └──────────────┬───────────────┘
┌─────────────────────────────┐                                      │
│         PostgreSQL          │                                      ▼
│  • sql/schema.sql (Star)    │◄───────────────────────►┌────────────────────────────┐
│  • sql/analysis_queries.sql │   Import / DirectQuery  │     Power BI Desktop       │
└─────────────────────────────┘                         │  4-Page Executive Report   │
                                                        └────────────────────────────┘
```

---

## Project Structure

```text
policy-analytics-dashboard/
├── data/
│   ├── raw/
│   │   └── insurance_policies_raw.csv        # 5,585 raw records (with duplicates/nulls/outliers)
│   └── processed/
│       ├── insurance_policies_cleaned.csv    # 5,498 validated, enriched policy rows
│       └── etl_metrics_summary.json          # Automated ETL audit & KPI summary
├── docs/
│   ├── resume_and_interview_prep.md          # ATS resume bullets & SQL/Power BI/PostgreSQL Q&A
│   └── screenshots/
│       └── README.md                         # Screenshot naming guide for Power BI pages
├── powerbi/
│   ├── exports/                              # Star-schema & KPI CSVs ready for Power BI
│   │   ├── fact_policies.csv
│   │   ├── dim_customers.csv
│   │   ├── dim_agents.csv
│   │   ├── dim_date.csv
│   │   ├── kpi_monthly_summary.csv
│   │   └── kpi_region_policy_summary.csv
│   └── dashboard_guide.md                    # Data model, DAX measures, and 4-page visual layout
├── sql/
│   ├── schema.sql                            # PostgreSQL star schema, indexes & analytical view
│   └── analysis_queries.sql                  # KPIs, JOINs, CTEs, LAG/LEAD & ranking queries
├── src/
│   ├── generate_dataset.py                   # Deterministic synthetic dataset generator
│   └── etl_pipeline.py                       # Pandas cleaning, feature engineering & DB loader
├── tests/
│   └── test_etl.py                           # Automated data-quality & ETL validation tests
├── .env.example                              # PostgreSQL environment variable template
├── .gitignore
└── requirements.txt
```

---

## Dataset & Data Dictionary

The dataset covers **5,498 cleaned insurance policies** (from **5,585 raw rows** after removing 75 duplicates, imputing 50 missing `No Claim` amounts, and dropping 12 rule-violating records) across **2,931 unique customers** and **40 regional agents** from **2023 to 2026**.

| Column | Type | Description |
|---|---|---|
| `policy_id` | VARCHAR | Unique policy identifier (`POL-100001`, ...) |
| `customer_id` | VARCHAR | Customer identifier (`CUST-10001`, ...) |
| `policy_type` | VARCHAR | Line of business (`Health`, `Auto`, `Life`, `Home`, `Travel`) |
| `premium` | NUMERIC | Annual/term policy premium ($) |
| `sum_assured` | NUMERIC | Maximum insured coverage ($) |
| `start_date` | DATE | Policy effective start date |
| `end_date` | DATE | Policy expiration date |
| `claim_amount` | NUMERIC | Claim amount filed ($) |
| `claim_status` | VARCHAR | `No Claim`, `Approved`, `Pending`, `Rejected` |
| `region` | VARCHAR | Geographic region (`North`, `South`, `East`, `West`, `Central`) |
| `agent_id` | VARCHAR | Assigned sales agent (`AGT-101` – `AGT-140`) |

*Engineered fields in cleaned/fact exports:* `settled_claim_amount`, `claim_ratio_pct`, `policy_tenure_days`, `is_active`, `is_expired`, `is_renewed`, `start_year_month`.

---

## Key Insights (Verified from ETL Output)

- **Portfolio Scale & Margin:** **$12.90M** (`$12,897,587.49`) in total written premium across **5,498** policies (**$1.63B** sum assured), with **$2.78M** (`$2,777,552.97`) in approved claims paid — yielding a healthy **21.54%** overall claim ratio and **78.46%** gross underwriting margin.
- **Line-of-Business Mix:** **Life** generates the highest premium (**$4.38M**, 1,099 policies) and carries the highest claim ratio (**34.46%**) due to high-severity payouts, while **Health** leads in policy volume (**1,794 policies**, **$4.28M** premium, **16.27%** claim ratio).
- **Regional Risk Variance:** **West** leads in both premium (**$2.96M**) and retention (**69.63%** renewal rate) with the lowest claim ratio (**15.13%**), whereas **East** (**27.60%**) and **North** (**26.14%**) exhibit elevated loss ratios requiring tighter underwriting.
- **Claim Experience Drives Churn:** Overall renewal rate across **3,895** expired policies is **65.88%** (**2,566** renewals), but expired policies with **Rejected** claims renew at only **35.71%** versus **66.52%** for **No Claim** policies — a **30.8 percentage-point** retention drop.

---

## Dashboard Screenshots

> Add exported PNG screenshots from Power BI Desktop to `docs/screenshots/` (see [`docs/screenshots/README.md`](docs/screenshots/README.md)).

| Page 1: Executive Overview | Page 2: Claims & Risk Analytics |
|---|---|
| ![Executive Overview](docs/screenshots/01_executive_overview.png) | ![Claims & Risk Analytics](docs/screenshots/02_claims_risk_analytics.png) |

| Page 3: Regional & Agent Performance | Page 4: Renewal & Customer Retention |
|---|---|
| ![Regional & Agent Performance](docs/screenshots/03_regional_agent_performance.png) | ![Renewal & Customer Retention](docs/screenshots/04_renewal_retention.png) |

---

## How to Run

### 1. Clone & Set Up Python Environment
```bash
git clone https://github.com/AshnTop11/resume-projects.git
cd resume-projects/policy-analytics-dashboard

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Generate Dataset & Run Pandas ETL (CSV / Power BI Mode)
```bash
python src/generate_dataset.py
python src/etl_pipeline.py --export-only
```
This outputs cleaned data to `data/processed/` and Power BI star-schema CSVs to `powerbi/exports/`.

### 3. Load into PostgreSQL & Run Analytical SQL
1. Create a PostgreSQL database (e.g., `CREATE DATABASE policy_analytics;`).
2. Copy `.env.example` to `.env` and fill in your PostgreSQL credentials.
3. Run the full ETL loader and SQL analysis queries:
```bash
python src/etl_pipeline.py
psql -U postgres -d policy_analytics -f sql/analysis_queries.sql
```

### 4. Build the Power BI Report
Open Power BI Desktop, import the CSVs from `powerbi/exports/` (or connect directly to PostgreSQL), and follow [`powerbi/dashboard_guide.md`](powerbi/dashboard_guide.md) to configure relationships, DAX measures, and the 4 report pages.

### 5. Run Verification Tests
```bash
python -m unittest discover -s tests -v
```
