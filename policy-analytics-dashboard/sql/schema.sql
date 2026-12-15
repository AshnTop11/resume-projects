-- =============================================================================
-- Policy Analytics Dashboard - PostgreSQL Schema (Star Schema)
-- =============================================================================

CREATE TABLE IF NOT EXISTS dim_customers (
    customer_id        VARCHAR(20) PRIMARY KEY,
    region             VARCHAR(20) NOT NULL,
    first_policy_date  DATE NOT NULL,
    customer_segment   VARCHAR(20) NOT NULL CHECK (customer_segment IN ('Standard', 'Gold', 'Platinum'))
);

CREATE TABLE IF NOT EXISTS dim_agents (
    agent_id           VARCHAR(20) PRIMARY KEY,
    agent_name         VARCHAR(100) NOT NULL,
    region             VARCHAR(20) NOT NULL,
    tenure_tier        VARCHAR(20) NOT NULL CHECK (tenure_tier IN ('Associate', 'Mid-Level', 'Senior'))
);

CREATE TABLE IF NOT EXISTS fact_policies (
    policy_id             VARCHAR(20) PRIMARY KEY,
    customer_id           VARCHAR(20) NOT NULL REFERENCES dim_customers(customer_id),
    agent_id              VARCHAR(20) NOT NULL REFERENCES dim_agents(agent_id),
    policy_type           VARCHAR(30) NOT NULL,
    premium               NUMERIC(12, 2) NOT NULL CHECK (premium > 0),
    sum_assured           NUMERIC(14, 2) NOT NULL CHECK (sum_assured >= premium),
    start_date            DATE NOT NULL,
    end_date              DATE NOT NULL CHECK (end_date > start_date),
    claim_amount          NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (claim_amount >= 0),
    settled_claim_amount  NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (settled_claim_amount >= 0),
    claim_status          VARCHAR(20) NOT NULL CHECK (claim_status IN ('No Claim', 'Approved', 'Pending', 'Rejected')),
    region                VARCHAR(20) NOT NULL,
    policy_tenure_days    INTEGER NOT NULL CHECK (policy_tenure_days > 0),
    is_active             BOOLEAN NOT NULL DEFAULT FALSE,
    is_expired            BOOLEAN NOT NULL DEFAULT FALSE,
    is_renewed            BOOLEAN NOT NULL DEFAULT FALSE,
    claim_ratio_pct       NUMERIC(8, 2) NOT NULL DEFAULT 0
);

-- Indexes for analytical queries & Power BI DirectQuery / import filtering
CREATE INDEX IF NOT EXISTS idx_fact_policies_start_date ON fact_policies (start_date);
CREATE INDEX IF NOT EXISTS idx_fact_policies_region_type ON fact_policies (region, policy_type);
CREATE INDEX IF NOT EXISTS idx_fact_policies_customer ON fact_policies (customer_id, policy_type, start_date);
CREATE INDEX IF NOT EXISTS idx_fact_policies_agent ON fact_policies (agent_id);
CREATE INDEX IF NOT EXISTS idx_fact_policies_claim_status ON fact_policies (claim_status);

-- Reusable executive view for BI reporting
CREATE OR REPLACE VIEW vw_policy_kpi_summary AS
SELECT
    p.region,
    p.policy_type,
    DATE_TRUNC('month', p.start_date)::DATE AS policy_month,
    COUNT(*) AS total_policies,
    SUM(CASE WHEN p.is_active THEN 1 ELSE 0 END) AS active_policies,
    SUM(p.premium) AS total_premium,
    SUM(p.sum_assured) AS total_sum_assured,
    SUM(p.settled_claim_amount) AS total_claims_paid,
    ROUND(
        (SUM(p.settled_claim_amount) / NULLIF(SUM(p.premium), 0)) * 100,
        2
    ) AS claim_ratio_pct,
    SUM(CASE WHEN p.is_expired THEN 1 ELSE 0 END) AS expired_policies,
    SUM(CASE WHEN p.is_renewed THEN 1 ELSE 0 END) AS renewed_policies,
    ROUND(
        (SUM(CASE WHEN p.is_renewed THEN 1 ELSE 0 END)::NUMERIC
            / NULLIF(SUM(CASE WHEN p.is_expired THEN 1 ELSE 0 END), 0)) * 100,
        2
    ) AS renewal_rate_pct
FROM fact_policies p
GROUP BY p.region, p.policy_type, DATE_TRUNC('month', p.start_date)::DATE;
