# Power BI Dashboard Layout & DAX Implementation Guide

This guide explains how to connect the cleaned exports in `powerbi/exports/` (or directly from PostgreSQL) into Power BI Desktop, configure the star-schema relationships, build the 4-page interactive report, and implement all DAX measures.

---

## 1. Data Model (Star Schema)

Import the following CSV files from `powerbi/exports/` (or connect via PostgreSQL connector to `dim_customers`, `dim_agents`, `fact_policies` plus a Power BI Date table):

| Table | Role | Key Column |
|---|---|---|
| `fact_policies` | Fact table (policy-level grain) | `policy_id` (PK) |
| `dim_customers` | Customer dimension | `customer_id` (PK) |
| `dim_agents` | Sales agent dimension | `agent_id` (PK) |
| `dim_date` | Calendar dimension | `date` (PK) |

### Relationships (All 1-to-Many, Single Cross-Filter Direction)
1. `dim_date[date]` **1 → \*** `fact_policies[start_date]` *(Active)*
2. `dim_date[date]` **1 → \*** `fact_policies[end_date]` *(Inactive — activated via `USERELATIONSHIP` for expiry/renewal cohorts)*
3. `dim_customers[customer_id]` **1 → \*** `fact_policies[customer_id]` *(Active)*
4. `dim_agents[agent_id]` **1 → \*** `fact_policies[agent_id]` *(Active)*

> **Tip:** Mark `dim_date` as the official Date Table (`Table Tools → Mark as date table → date`) and sort `dim_date[month_name]` by `dim_date[month_num]`.

---

## 2. Core DAX Measures (`_Measures` Table)

Create a dedicated blank measure table (`Enter Data → _Measures`) and add the following DAX measures:

```dax
-- ==========================================
-- PORTFOLIO VOLUME & PREMIUM MEASURES
-- ==========================================

Total Policies =
COUNTROWS ( fact_policies )

Active Policies =
CALCULATE (
    COUNTROWS ( fact_policies ),
    fact_policies[is_active] = TRUE ()
)

Total Premium =
SUM ( fact_policies[premium] )

Total Sum Assured =
SUM ( fact_policies[sum_assured] )

Avg Policy Premium =
AVERAGE ( fact_policies[premium] )

Premium Share % =
DIVIDE (
    [Total Premium],
    CALCULATE ( [Total Premium], ALL ( fact_policies ) ),
    0
)

-- ==========================================
-- CLAIMS & UNDERWRITING RISK MEASURES
-- ==========================================

Total Claims Paid =
CALCULATE (
    SUM ( fact_policies[settled_claim_amount] ),
    fact_policies[claim_status] = "Approved"
)

Pending Claim Reserve =
CALCULATE (
    SUM ( fact_policies[claim_amount] ),
    fact_policies[claim_status] = "Pending"
)

Claims Filed Count =
CALCULATE (
    COUNTROWS ( fact_policies ),
    fact_policies[claim_status] IN { "Approved", "Pending", "Rejected" }
)

Claim Frequency % =
DIVIDE ( [Claims Filed Count], [Total Policies], 0 )

Claim Ratio % =
DIVIDE ( [Total Claims Paid], [Total Premium], 0 )

Net Underwriting Margin =
[Total Premium] - [Total Claims Paid]

Underwriting Margin % =
DIVIDE ( [Net Underwriting Margin], [Total Premium], 0 )

-- ==========================================
-- RENEWAL & RETENTION MEASURES
-- ==========================================

Expired Policies =
CALCULATE (
    COUNTROWS ( fact_policies ),
    fact_policies[is_expired] = TRUE ()
)

Renewed Policies =
CALCULATE (
    COUNTROWS ( fact_policies ),
    fact_policies[is_renewed] = TRUE ()
)

Renewal Rate % =
DIVIDE ( [Renewed Policies], [Expired Policies], 0 )

-- Cohort renewal rate by policy expiry date (uses inactive relationship)
Renewal Rate by Expiry Month % =
CALCULATE (
    [Renewal Rate %],
    USERELATIONSHIP ( dim_date[date], fact_policies[end_date] )
)

-- ==========================================
-- TIME INTELLIGENCE & ROLLING TRENDS
-- ==========================================

Prior Month Premium =
CALCULATE (
    [Total Premium],
    DATEADD ( dim_date[date], -1, MONTH )
)

MoM Premium Growth % =
DIVIDE (
    [Total Premium] - [Prior Month Premium],
    [Prior Month Premium],
    BLANK ()
)

Rolling 3M Claim Ratio % =
VAR LastVisibleDate = MAX ( dim_date[date] )
VAR Period3M =
    DATESINPERIOD ( dim_date[date], LastVisibleDate, -3, MONTH )
VAR Claims3M =
    CALCULATE ( [Total Claims Paid], Period3M )
VAR Premium3M =
    CALCULATE ( [Total Premium], Period3M )
RETURN
    DIVIDE ( Claims3M, Premium3M, 0 )

YTD Premium =
TOTALYTD ( [Total Premium], dim_date[date] )
```

---

## 3. Dashboard Pages & Visual Blueprint

### Global Header & Slicer Panel (Repeated Across All Pages)
- **Title Banner:** `Policy Analytics Dashboard` + last refreshed timestamp card
- **Global Slicers:**
  - `dim_date[year]` (Tile / Horizontal buttons: 2023, 2024, 2025, 2026)
  - `fact_policies[region]` (Dropdown / Multi-select)
  - `fact_policies[policy_type]` (Dropdown / Multi-select)
  - `dim_customers[customer_segment]` (Standard / Gold / Platinum)
- **Page Navigation Buttons:** Top-right pill navigator (`Overview`, `Claims & Risk`, `Regional & Agents`, `Renewals`)

---

### Page 1: Executive Overview
*Purpose: Single-screen portfolio health check for leadership.*

1. **Top KPI Card Row (5 Cards):**
   - `Total Premium` (formatted `$#,##0.0M` with MoM Growth % callout)
   - `Total Policies` (with `Active Policies` subtitle)
   - `Claim Ratio %` (conditional color: green `< 35%`, amber `35–50%`, red `> 50%`)
   - `Renewal Rate %` (target reference line `75%`)
   - `Net Underwriting Margin` (with `Underwriting Margin %`)
2. **Line & Clustered Column Chart (Left 60%):**
   - X-Axis: `dim_date[year_month]`
   - Column Y-Axis: `Total Premium`
   - Line Y-Axis: `Rolling 3M Claim Ratio %`
3. **Donut / Stacked Bar Chart (Right 40%):**
   - Legend: `fact_policies[policy_type]`
   - Values: `Total Premium` & `Premium Share %`
4. **Matrix Table (Bottom Full Width):**
   - Rows: `fact_policies[policy_type]`
   - Values: `Total Policies`, `Total Premium`, `Total Claims Paid`, `Claim Ratio %`, `Renewal Rate %`, `Underwriting Margin %`
   - Conditional formatting: Data bars on `Total Premium`; background color scale on `Claim Ratio %`.

---

### Page 2: Claims & Risk Analytics
*Purpose: Identify loss drivers, seasonal claim spikes, and high-severity outliers.*

1. **Top KPI Cards:** `Total Claims Paid`, `Pending Claim Reserve`, `Claims Filed Count`, `Claim Frequency %`
2. **Stacked Bar Chart:** `Claim Status` breakdown (`Approved`, `Pending`, `Rejected`, `No Claim`) by `Policy Type`
3. **Clustered Bar / Column Chart:** `Claim Ratio %` by `Region` and `Policy Type` (with a constant target line at portfolio average)
4. **Scatter Plot (Risk Quadrant):**
   - Details: `fact_policies[policy_id]` (or aggregated by `policy_type` + `region`)
   - X-Axis: `Avg Policy Premium`
   - Y-Axis: `Claim Ratio %`
   - Size: `Total Claims Paid`
5. **High-Severity Claims Table (Top 25 Claims):**
   - Columns: `policy_id`, `policy_type`, `region`, `agent_name`, `premium`, `sum_assured`, `settled_claim_amount`, `claim_ratio_pct`
   - Visual-level filter: `claim_status = "Approved"`, sorted descending by `settled_claim_amount`.

---

### Page 3: Regional & Agent Performance
*Purpose: Track regional revenue contribution and sales agent productivity.*

1. **Filled / Bubble Map or Clustered Bar Chart:** `Total Premium` and `Renewal Rate %` by `Region`
2. **100% Stacked Column Chart:** `Policy Type` mix within each `Region`
3. **Top 10 Agents Leaderboard (Clustered Bar Chart):**
   - Y-Axis: `dim_agents[agent_name]`
   - X-Axis: `Total Premium`
   - Tooltip: `Total Policies`, `Claim Ratio %`, `Renewal Rate %`, `tenure_tier`
4. **Agent Matrix with Drill-Through:**
   - Rows: `dim_agents[region]` → `dim_agents[tenure_tier]` → `dim_agents[agent_name]`
   - Values: `Total Policies`, `Total Premium`, `Claim Ratio %`, `Renewal Rate %`

---

### Page 4: Renewal & Customer Retention
*Purpose: Monitor retention across expiry cohorts, customer segments, and claim experiences.*

1. **KPI Cards:** `Expired Policies`, `Renewed Policies`, `Renewal Rate %`, `Unique Customers`
2. **Line Chart (Cohort Retention Trend):**
   - X-Axis: `dim_date[year_month]`
   - Y-Axis: `Renewal Rate by Expiry Month %`
3. **Clustered Bar Chart:** `Renewal Rate %` by `dim_customers[customer_segment]` (`Platinum`, `Gold`, `Standard`)
4. **Clustered Column Chart (Claim Impact on Churn):**
   - X-Axis: `fact_policies[claim_status]` (`No Claim`, `Approved`, `Pending`, `Rejected`)
   - Y-Axis: `Renewal Rate %` *(highlights how rejected claims suppress renewals)*
5. **Upcoming Expiries Action Table:**
   - Filter: `is_active = TRUE` and `end_date` within next 60 days
   - Columns: `policy_id`, `customer_id`, `customer_segment`, `policy_type`, `end_date`, `premium`, `agent_name`

---

## 4. Recommended Color Theme (Accessible Executive Palette)
- **Primary Navy:** `#1B365D` (Headers, primary bars)
- **Teal Accent:** `#008080` (Positive metrics, renewals)
- **Amber Warning:** `#E69F00` (Pending claims, watchlist)
- **Crimson Alert:** `#C0392B` (High claim ratio / loss outliers)
- **Neutral Canvas:** `#F7F9FC` background with `#FFFFFF` card containers and `#E2E8F0` 1px borders.
