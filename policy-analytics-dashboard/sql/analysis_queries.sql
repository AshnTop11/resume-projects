-- =============================================================================
-- Policy Analytics Dashboard - Analytical SQL Queries (PostgreSQL)
-- Covers: Executive KPIs, Claim Ratio, Renewal Rate, Regional/Type Performance,
--         Monthly Trends, Agent Leaderboards, and Outlier Claim Detection
-- Techniques: JOINs, CTEs, Window Functions (LAG, LEAD, RANK, SUM/AVG OVER)
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. Executive Portfolio KPIs (Total Premium, Claim Ratio, Renewal Rate)
-- -----------------------------------------------------------------------------
WITH portfolio_totals AS (
    SELECT
        COUNT(*) AS total_policies,
        COUNT(DISTINCT customer_id) AS unique_customers,
        SUM(CASE WHEN is_active THEN 1 ELSE 0 END) AS active_policies,
        SUM(premium) AS total_premium,
        SUM(sum_assured) AS total_exposure,
        SUM(settled_claim_amount) AS total_claims_paid,
        SUM(CASE WHEN claim_status = 'Pending' THEN claim_amount ELSE 0 END) AS pending_claim_reserve,
        SUM(CASE WHEN is_expired THEN 1 ELSE 0 END) AS expired_policies,
        SUM(CASE WHEN is_renewed THEN 1 ELSE 0 END) AS renewed_policies
    FROM fact_policies
)
SELECT
    total_policies,
    unique_customers,
    active_policies,
    ROUND(total_premium, 2) AS total_premium,
    ROUND(total_exposure, 2) AS total_sum_assured,
    ROUND(total_claims_paid, 2) AS total_claims_paid,
    ROUND(pending_claim_reserve, 2) AS pending_claim_reserve,
    ROUND((total_claims_paid / NULLIF(total_premium, 0)) * 100, 2) AS claim_ratio_pct,
    ROUND(((total_premium - total_claims_paid) / NULLIF(total_premium, 0)) * 100, 2) AS underwriting_margin_pct,
    ROUND((renewed_policies::NUMERIC / NULLIF(expired_policies, 0)) * 100, 2) AS renewal_rate_pct
FROM portfolio_totals;


-- -----------------------------------------------------------------------------
-- 2. Policy-Type Performance with Premium Share & Profitability Ranking
-- -----------------------------------------------------------------------------
WITH type_metrics AS (
    SELECT
        policy_type,
        COUNT(*) AS policy_count,
        ROUND(AVG(premium), 2) AS avg_premium,
        ROUND(AVG(sum_assured), 2) AS avg_sum_assured,
        ROUND(SUM(premium), 2) AS total_premium,
        ROUND(SUM(settled_claim_amount), 2) AS total_claims_paid,
        SUM(CASE WHEN claim_status IN ('Approved', 'Pending', 'Rejected') THEN 1 ELSE 0 END) AS claims_filed,
        SUM(CASE WHEN is_expired THEN 1 ELSE 0 END) AS expired_count,
        SUM(CASE WHEN is_renewed THEN 1 ELSE 0 END) AS renewed_count
    FROM fact_policies
    GROUP BY policy_type
)
SELECT
    policy_type,
    policy_count,
    ROUND((total_premium / SUM(total_premium) OVER ()) * 100, 2) AS premium_share_pct,
    total_premium,
    total_claims_paid,
    ROUND((total_claims_paid / NULLIF(total_premium, 0)) * 100, 2) AS claim_ratio_pct,
    ROUND((claims_filed::NUMERIC / NULLIF(policy_count, 0)) * 100, 2) AS claim_frequency_pct,
    ROUND((renewed_count::NUMERIC / NULLIF(expired_count, 0)) * 100, 2) AS renewal_rate_pct,
    RANK() OVER (ORDER BY (total_premium - total_claims_paid) DESC) AS net_margin_rank
FROM type_metrics
ORDER BY total_premium DESC;


-- -----------------------------------------------------------------------------
-- 3. Region-Wise & Policy-Type Matrix (JOIN with Customers + Window Share)
-- -----------------------------------------------------------------------------
WITH region_type_agg AS (
    SELECT
        p.region,
        p.policy_type,
        COUNT(DISTINCT p.customer_id) AS customers,
        COUNT(*) AS policies,
        SUM(p.premium) AS total_premium,
        SUM(p.settled_claim_amount) AS claims_paid,
        SUM(CASE WHEN c.customer_segment = 'Platinum' THEN 1 ELSE 0 END) AS platinum_policies
    FROM fact_policies p
    INNER JOIN dim_customers c
        ON p.customer_id = c.customer_id
    GROUP BY p.region, p.policy_type
)
SELECT
    region,
    policy_type,
    customers,
    policies,
    platinum_policies,
    ROUND(total_premium, 2) AS total_premium,
    ROUND(claims_paid, 2) AS claims_paid,
    ROUND((claims_paid / NULLIF(total_premium, 0)) * 100, 2) AS claim_ratio_pct,
    ROUND(
        (total_premium / NULLIF(SUM(total_premium) OVER (PARTITION BY region), 0)) * 100,
        2
    ) AS pct_of_region_premium
FROM region_type_agg
ORDER BY region, total_premium DESC;


-- -----------------------------------------------------------------------------
-- 4. Monthly Premium & Claims Trend with MoM Growth and 3-Month Rolling Average
-- -----------------------------------------------------------------------------
WITH monthly_base AS (
    SELECT
        DATE_TRUNC('month', start_date)::DATE AS month_start,
        COUNT(*) AS policies_issued,
        SUM(premium) AS monthly_premium,
        SUM(settled_claim_amount) AS monthly_claims_paid,
        SUM(CASE WHEN is_expired THEN 1 ELSE 0 END) AS expired_policies,
        SUM(CASE WHEN is_renewed THEN 1 ELSE 0 END) AS renewed_policies
    FROM fact_policies
    GROUP BY DATE_TRUNC('month', start_date)::DATE
),
monthly_enriched AS (
    SELECT
        month_start,
        policies_issued,
        ROUND(monthly_premium, 2) AS monthly_premium,
        ROUND(monthly_claims_paid, 2) AS monthly_claims_paid,
        ROUND((monthly_claims_paid / NULLIF(monthly_premium, 0)) * 100, 2) AS monthly_claim_ratio_pct,
        ROUND((renewed_policies::NUMERIC / NULLIF(expired_policies, 0)) * 100, 2) AS monthly_renewal_rate_pct,
        LAG(monthly_premium) OVER (ORDER BY month_start) AS prev_month_premium,
        ROUND(
            AVG(monthly_premium) OVER (
                ORDER BY month_start
                ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
            ),
            2
        ) AS rolling_3m_avg_premium,
        ROUND(
            SUM(monthly_premium) OVER (
                PARTITION BY EXTRACT(YEAR FROM month_start)
                ORDER BY month_start
            ),
            2
        ) AS ytd_cumulative_premium
    FROM monthly_base
)
SELECT
    month_start,
    policies_issued,
    monthly_premium,
    rolling_3m_avg_premium,
    ytd_cumulative_premium,
    ROUND(
        ((monthly_premium - prev_month_premium) / NULLIF(prev_month_premium, 0)) * 100,
        2
    ) AS mom_premium_growth_pct,
    monthly_claims_paid,
    monthly_claim_ratio_pct,
    monthly_renewal_rate_pct
FROM monthly_enriched
ORDER BY month_start;


-- -----------------------------------------------------------------------------
-- 5. Pure SQL Renewal Detection via Window Functions (LEAD) & Segment Retention
--    Demonstrates deriving renewal behavior directly from policy start/end dates
-- -----------------------------------------------------------------------------
WITH policy_sequence AS (
    SELECT
        p.policy_id,
        p.customer_id,
        c.customer_segment,
        p.region,
        p.policy_type,
        p.start_date,
        p.end_date,
        p.claim_status,
        p.is_expired,
        LEAD(p.start_date) OVER (
            PARTITION BY p.customer_id, p.policy_type
            ORDER BY p.start_date, p.policy_id
        ) AS next_policy_start
    FROM fact_policies p
    INNER JOIN dim_customers c
        ON p.customer_id = c.customer_id
),
renewal_classified AS (
    SELECT
        *,
        CASE
            WHEN is_expired
             AND next_policy_start IS NOT NULL
             AND (next_policy_start - end_date) BETWEEN -7 AND 60
            THEN 1
            ELSE 0
        END AS sql_is_renewed
    FROM policy_sequence
)
SELECT
    region,
    customer_segment,
    COUNT(*) FILTER (WHERE is_expired) AS expired_policies,
    SUM(sql_is_renewed) AS renewed_policies,
    ROUND(
        (SUM(sql_is_renewed)::NUMERIC / NULLIF(COUNT(*) FILTER (WHERE is_expired), 0)) * 100,
        2
    ) AS sql_renewal_rate_pct
FROM renewal_classified
GROUP BY region, customer_segment
ORDER BY region, sql_renewal_rate_pct DESC;


-- -----------------------------------------------------------------------------
-- 6. Top 3 Agents per Region (JOIN + DENSE_RANK Window Function)
-- -----------------------------------------------------------------------------
WITH agent_kpis AS (
    SELECT
        a.region,
        a.agent_id,
        a.agent_name,
        a.tenure_tier,
        COUNT(p.policy_id) AS policies_sold,
        ROUND(SUM(p.premium), 2) AS total_premium_written,
        ROUND(SUM(p.settled_claim_amount), 2) AS claims_incurred,
        ROUND((SUM(p.settled_claim_amount) / NULLIF(SUM(p.premium), 0)) * 100, 2) AS agent_claim_ratio_pct,
        ROUND(
            (SUM(CASE WHEN p.is_renewed THEN 1 ELSE 0 END)::NUMERIC
                / NULLIF(SUM(CASE WHEN p.is_expired THEN 1 ELSE 0 END), 0)) * 100,
            2
        ) AS agent_renewal_rate_pct
    FROM dim_agents a
    INNER JOIN fact_policies p
        ON a.agent_id = p.agent_id
    GROUP BY a.region, a.agent_id, a.agent_name, a.tenure_tier
),
ranked_agents AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY region
            ORDER BY total_premium_written DESC
        ) AS region_rank
    FROM agent_kpis
)
SELECT
    region,
    region_rank,
    agent_id,
    agent_name,
    tenure_tier,
    policies_sold,
    total_premium_written,
    agent_claim_ratio_pct,
    agent_renewal_rate_pct
FROM ranked_agents
WHERE region_rank <= 3
ORDER BY region, region_rank;


-- -----------------------------------------------------------------------------
-- 7. High-Risk Claim Outlier Detection (Severity vs. Policy-Type Average)
-- -----------------------------------------------------------------------------
WITH claim_benchmarks AS (
    SELECT
        p.policy_id,
        p.customer_id,
        p.policy_type,
        p.region,
        a.agent_name,
        p.premium,
        p.sum_assured,
        p.settled_claim_amount,
        p.claim_ratio_pct,
        ROUND(
            AVG(NULLIF(p.settled_claim_amount, 0)) OVER (PARTITION BY p.policy_type),
            2
        ) AS avg_type_claim,
        NTILE(4) OVER (
            PARTITION BY p.policy_type
            ORDER BY p.settled_claim_amount DESC
        ) AS severity_quartile
    FROM fact_policies p
    INNER JOIN dim_agents a
        ON p.agent_id = a.agent_id
    WHERE p.claim_status = 'Approved'
)
SELECT
    policy_id,
    customer_id,
    policy_type,
    region,
    agent_name,
    premium,
    sum_assured,
    settled_claim_amount,
    avg_type_claim,
    ROUND(settled_claim_amount / NULLIF(avg_type_claim, 0), 2) AS multiple_of_type_avg,
    claim_ratio_pct
FROM claim_benchmarks
WHERE settled_claim_amount > avg_type_claim * 2.5
   OR (settled_claim_amount / NULLIF(sum_assured, 0)) > 0.50
ORDER BY settled_claim_amount DESC
LIMIT 25;
