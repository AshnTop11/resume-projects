# Resume Bullet Points & Interview Preparation Guide

---

## 1. ATS-Optimized Resume Bullet Points

Pick 3–4 bullets depending on space on your resume (or tailor by role: **Data Analyst**, **BI Developer**, or **Analytics Engineer**):

### Option A — Balanced Data Analyst / BI Focus (Recommended)
- **Built an end-to-end Policy Analytics Dashboard** using **Python (Pandas)**, **PostgreSQL**, and **Power BI** to analyze **5,498** insurance policies representing **$12.90M** in written premium and **$1.63B** in coverage across 5 regions and 5 policy lines.
- **Engineered an automated Pandas ETL pipeline** to standardize raw policy records, remove **75** duplicates, impute missing claim values, and validate business rules—producing a 4-table **star schema** (`fact_policies`, `dim_customers`, `dim_agents`, `dim_date`).
- **Authored advanced PostgreSQL queries** leveraging **CTEs, multi-table JOINs, and window functions (`LEAD`, `LAG`, `DENSE_RANK`, rolling averages)** to quantify a **21.54% claim ratio**, **65.88% renewal rate**, and a **30.8 pp retention drop** after rejected claims.
- **Designed a 4-page Power BI executive dashboard** with **20+ DAX measures** (MoM growth, rolling 3-month claim ratio, `USERELATIONSHIP` cohort retention) and regional/agent drill-downs, identifying **East (27.60%)** and **North (26.14%)** as top loss-ratio markets.

### Option B — Condensed 3-Bullet Version (Matches Compact Resume Layout)
- **Built an end-to-end Policy Analytics Dashboard** integrating **Python (Pandas)**, **PostgreSQL**, and **Power BI** across **5,498** policies (**$12.90M** premium), tracking claim ratio (**21.54%**), renewal rate (**65.88%**), and regional profitability.
- **Automated data cleaning and PostgreSQL star-schema loading** with Pandas and SQLAlchemy, deduplicating and validating **5,585** raw records into indexed fact/dimension tables (`dim_customers`, `dim_agents`, `fact_policies`).
- **Developed SQL (CTEs, `LEAD`/`LAG` window functions) and DAX KPIs** covering monthly rolling claim trends, agent leaderboards, and claim-driven churn—uncovering a **35.71%** renewal rate on rejected claims vs. **66.52%** on claim-free policies.

---

## 2. Interview Talking Points & Q&A

### A. Project Walkthrough (60-Second Pitch)
> "I built an end-to-end Policy Analytics Dashboard simulating an insurance portfolio of ~5,500 policies and $12.9M in premium. First, I wrote a Python/Pandas ETL script that ingests messy raw policy data, deduplicates `policy_id`s, validates date/premium constraints, derives renewal flags across consecutive customer terms, and loads a normalized star schema into PostgreSQL. Next, I wrote SQL analytical queries using CTEs, JOINs, and window functions to compute claim ratios, 3-month rolling premium averages, agent rankings, and cohort renewals. Finally, I exported star-schema tables to Power BI and authored DAX measures for executive, claims, regional/agent, and retention pages. One key finding was that rejected claims cut customer renewal rates nearly in half—from 66.5% down to 35.7%."

---

### B. SQL & PostgreSQL Interview Q&A

**Q1. How did you calculate renewal rate in SQL without a pre-built `is_renewed` flag?**
- **Answer:** Using the `LEAD()` window function partitioned by `(customer_id, policy_type)` and ordered by `start_date`:
  ```sql
  LEAD(start_date) OVER (PARTITION BY customer_id, policy_type ORDER BY start_date, policy_id)
  ```
  For expired policies (`end_date <= current_date`), if the next policy's `start_date` falls within `-7` to `+60` days of the current `end_date`, it counts as a renewal. Dividing renewed expired policies by total expired policies gives the exact renewal rate without double-counting active policies.

**Q2. Why use CTEs (`WITH` clauses) instead of nested subqueries?**
- **Answer:** CTEs separate data preparation into readable, modular stages (e.g., `monthly_base` → `monthly_enriched` → final MoM growth output). In PostgreSQL 12+, non-recursive CTEs are inlined by default unless `MATERIALIZED` is specified, so you get readability without forcing unnecessary materialization barriers.

**Q3. How do `RANK()`, `DENSE_RANK()`, and `ROW_NUMBER()` differ—and which did you use for the agent leaderboard?**
- **Answer:**
  - `ROW_NUMBER()` assigns unique sequential integers even on ties.
  - `RANK()` leaves gaps after ties (`1, 1, 3`).
  - `DENSE_RANK()` leaves no gaps (`1, 1, 2`).
  I used `DENSE_RANK() OVER (PARTITION BY region ORDER BY total_premium_written DESC)` so tied top-performing agents in a region share the same rank without skipping rank positions when filtering `WHERE region_rank <= 3`.

**Q4. How did you optimize PostgreSQL performance for analytical queries?**
- **Answer:**
  1. **Normalized Star Schema:** Separated `dim_customers` and `dim_agents` from `fact_policies` to reduce redundant text storage and enforce foreign-key integrity.
  2. **Targeted B-Tree Indexes:** Added composite and single-column indexes on `(start_date)`, `(region, policy_type)`, `(customer_id, policy_type, start_date)` (matching the `LEAD` partition/sort order!), `(agent_id)`, and `(claim_status)`.
  3. **Check Constraints:** Enforced `premium > 0`, `sum_assured >= premium`, and `end_date > start_date` at the DB layer so bad ETL data cannot corrupt downstream BI reports.
  4. **Materialized/Logical Views:** Exposed `vw_policy_kpi_summary` for repeatable BI consumption.

**Q5. How do you compute a 3-month rolling average in PostgreSQL?**
- **Answer:** Aggregate to monthly grain first in a CTE, then apply a framed window function:
  ```sql
  AVG(monthly_premium) OVER (
      ORDER BY month_start
      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
  )
  ```
  *Key nuance:* If some months could have zero rows, generate a complete month spine with `generate_series()` and `LEFT JOIN` before applying `ROWS BETWEEN 2 PRECEDING`, or use `RANGE BETWEEN INTERVAL '2 months' PRECEDING AND CURRENT ROW`.

---

### C. Power BI & DAX Interview Q&A

**Q6. Why did you model the Power BI dataset as a star schema instead of one flat CSV?**
- **Answer:** A star schema (`fact_policies` surrounded by `dim_customers`, `dim_agents`, `dim_date`) avoids repeating dimension attributes, reduces VertiPaq memory footprint via better dictionary compression, eliminates ambiguous filter paths, and ensures Power BI time-intelligence functions (`TOTALYTD`, `DATEADD`, `DATESINPERIOD`) work reliably against a dedicated, contiguous `dim_date` table.

**Q7. Explain `CALCULATE` and filter context using one of your dashboard measures.**
- **Answer:** In `Total Claims Paid = CALCULATE(SUM(fact_policies[settled_claim_amount]), fact_policies[claim_status] = "Approved")`, `CALCULATE` evaluates the expression in a modified filter context—overriding or intersecting any existing filter on `claim_status` so only settled/approved claims are summed, even if the user hasn't added a `claim_status` slicer.

**Q8. How did you handle policies having both `start_date` and `end_date` in Power BI?**
- **Answer:** A table can only have one active relationship to `dim_date`. I kept `dim_date[date] → fact_policies[start_date]` as the active relationship for issuance/premium trends, and created an **inactive** relationship to `fact_policies[end_date]`. On the Renewals page, the `Renewal Rate by Expiry Month %` measure activates it on demand using `USERELATIONSHIP(dim_date[date], fact_policies[end_date])`.

**Q9. Why did you use `DIVIDE(a, b, 0)` instead of `a / b` in DAX?**
- **Answer:** `DIVIDE()` safely handles zero or blank denominators without throwing `Infinity` or `NaN` errors in visuals, and it simplifies error handling cleanly compared to writing verbose `IF(b = 0, 0, a / b)` checks.

**Q10. How did you validate that Power BI numbers matched PostgreSQL and Pandas?**
- **Answer:** I reconciled portfolio totals (`Total Premium = $12,897,587.49`, `Approved Claims = $2,777,552.97`, `Claim Ratio = 21.54%`, `Renewal Rate = 65.88%`) across the Python `etl_metrics_summary.json` output, PostgreSQL `analysis_queries.sql` Query #1, and Power BI's Executive Overview KPI cards.

---

### D. Python (Pandas) ETL Interview Q&A

**Q11. What data quality issues did your ETL pipeline catch and how did you handle them?**
- **Answer:** The raw CSV (`5,585` rows) contained duplicate `policy_id` records (`75` removed), inconsistent casing and whitespace (`strip()` + `title()`), missing `claim_amount` values on `No Claim` policies (`50` imputed to `0.0`), and invalid business records such as negative premiums or `end_date < start_date` (`12` quarantined/dropped), leaving `5,498` verified rows.

**Q12. How would you scale this pipeline if the dataset grew from 5,500 rows to 50 million rows?**
- **Answer:**
  - Replace full-table `TRUNCATE + reload` with incremental partitioning / watermark-based upserts (`INSERT ... ON CONFLICT DO UPDATE` or PostgreSQL `COPY` into a staging table).
  - Switch in-memory Pandas processing to chunked reads, **Polars** / **DuckDB**, or **PySpark**.
  - Partition `fact_policies` in PostgreSQL by `RANGE (start_date)` (monthly/yearly partitions) and schedule orchestration via Airflow or Dagster.
