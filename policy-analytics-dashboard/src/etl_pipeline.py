"""Pandas ETL pipeline: clean raw insurance policies, export Power BI CSVs, and load PostgreSQL.

Usage:
    python src/etl_pipeline.py --export-only
    python src/etl_pipeline.py                  # cleans, exports CSVs, and loads PostgreSQL
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

AS_OF_DATE = pd.Timestamp(date(2026, 12, 15))

AGENT_NAMES = [
    "Aarav Mehta", "Priya Nair", "Rohan Kulkarni", "Sneha Verma",
    "Vikram Joshi", "Ananya Iyer", "Karthik Rao", "Divya Menon",
    "Siddharth Kapoor", "Meera Pillai", "Arjun Malhotra", "Neha Sharma",
    "Rahul Deshmukh", "Pooja Bansal", "Nikhil Tiwari", "Kavita Sinha",
    "Aditya Chatterjee", "Shruti Patel", "Manish Gupta", "Ritu Chauhan",
    "Devendra Yadav", "Swati Mishra", "Pranav Saxena", "Ishita Bose",
    "Gaurav Khanna", "Tanvi Kulkarni", "Harsh Vardhan", "Nandini Hegde",
    "Saurabh Jain", "Komal Arora", "Varun Bhatia", "Aishwarya Nambiar",
    "Deepak Choudhary", "Bhavna Parekh", "Kunal Sengupta", "Simran Gill",
    "Tarun Agarwal", "Ritika Joshi", "Abhishek Pandey", "Pallavi Reddy",
]


def load_and_clean_policies(raw_csv_path: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read raw policy CSV and apply standardization, validation, and feature engineering."""
    df = pd.read_csv(raw_csv_path, dtype={"policy_id": str, "customer_id": str, "agent_id": str})
    audit: dict[str, int] = {"raw_rows": int(len(df))}

    # Standardize string columns
    for col in ("policy_id", "customer_id", "agent_id", "policy_type", "claim_status", "region"):
        df[col] = df[col].fillna("").astype(str).str.strip()
        df.loc[df[col] == "", col] = pd.NA

    df["policy_type"] = df["policy_type"].str.title()
    df["region"] = df["region"].str.title()
    df["claim_status"] = df["claim_status"].str.title()

    # Deduplicate by policy_id
    before_dedup = len(df)
    df = df.drop_duplicates(subset=["policy_id"], keep="first").copy()
    audit["duplicates_removed"] = int(before_dedup - len(df))

    # Parse dates & numerics
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce")
    df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce")
    df["premium"] = pd.to_numeric(df["premium"], errors="coerce")
    df["sum_assured"] = pd.to_numeric(df["sum_assured"], errors="coerce")
    df["claim_amount"] = pd.to_numeric(df["claim_amount"], errors="coerce")

    # Fill missing claim_amount for No Claim / Rejected policies
    missing_claims_mask = df["claim_amount"].isna() & df["claim_status"].isin(["No Claim", "Rejected"])
    audit["null_claims_imputed"] = int(missing_claims_mask.sum())
    df.loc[missing_claims_mask, "claim_amount"] = 0.0
    df["claim_amount"] = df["claim_amount"].fillna(0.0)

    # Validate business rules (positive premium, valid date order, non-negative claim)
    valid_mask = (
        df["policy_id"].notna()
        & df["customer_id"].notna()
        & df["start_date"].notna()
        & df["end_date"].notna()
        & (df["end_date"] > df["start_date"])
        & (df["premium"] > 0)
        & (df["sum_assured"] >= df["premium"])
        & (df["claim_amount"] >= 0)
    )
    audit["invalid_rows_dropped"] = int((~valid_mask).sum())
    df = df.loc[valid_mask].copy()

    # Enforce claim_amount = 0 for No Claim / Rejected
    df.loc[df["claim_status"].isin(["No Claim", "Rejected"]), "claim_amount"] = 0.0

    # Feature engineering: policy tenure, active flag, settled claim amount, claim ratio
    df["policy_tenure_days"] = (df["end_date"] - df["start_date"]).dt.days
    df["is_active"] = (df["start_date"] <= AS_OF_DATE) & (df["end_date"] > AS_OF_DATE)
    df["is_expired"] = df["end_date"] <= AS_OF_DATE
    df["settled_claim_amount"] = np.where(df["claim_status"] == "Approved", df["claim_amount"], 0.0)
    df["claim_ratio_pct"] = np.round((df["settled_claim_amount"] / df["premium"]) * 100.0, 2)
    df["start_year_month"] = df["start_date"].dt.to_period("M").astype(str)

    # Renewal detection using window-like LEAD shift within (customer_id, policy_type)
    df = df.sort_values(["customer_id", "policy_type", "start_date", "policy_id"]).reset_index(drop=True)
    next_start = df.groupby(["customer_id", "policy_type"])["start_date"].shift(-1)
    days_to_renew = (next_start - df["end_date"]).dt.days
    df["is_renewed"] = df["is_expired"] & next_start.notna() & (days_to_renew >= -7) & (days_to_renew <= 60)

    audit["clean_rows"] = int(len(df))
    return df, audit


def build_dimension_and_summary_tables(
    df: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Build star-schema dimension tables and pre-aggregated KPI exports for Power BI."""
    # dim_customers
    cust_agg = (
        df.sort_values("start_date")
        .groupby("customer_id", as_index=False)
        .agg(
            region=("region", "first"),
            first_policy_date=("start_date", "min"),
            total_policies=("policy_id", "count"),
            lifetime_premium=("premium", "sum"),
        )
    )
    cust_agg["customer_segment"] = np.where(
        cust_agg["lifetime_premium"] >= 6000,
        "Platinum",
        np.where(cust_agg["lifetime_premium"] >= 2500, "Gold", "Standard"),
    )
    dim_customers = cust_agg[["customer_id", "region", "first_policy_date", "customer_segment"]].copy()

    # dim_agents
    agent_ids = sorted(df["agent_id"].unique())
    agent_region = df.groupby("agent_id")["region"].agg(lambda s: s.mode().iloc[0]).to_dict()
    agent_records = []
    for idx, aid in enumerate(agent_ids):
        name = AGENT_NAMES[idx] if idx < len(AGENT_NAMES) else f"Agent {aid}"
        tier = "Senior" if idx % 3 == 0 else ("Mid-Level" if idx % 3 == 1 else "Associate")
        agent_records.append(
            {
                "agent_id": aid,
                "agent_name": name,
                "region": agent_region[aid],
                "tenure_tier": tier,
            }
        )
    dim_agents = pd.DataFrame(agent_records)

    # dim_date covering min(start_date) to max(end_date)
    date_range = pd.date_range(df["start_date"].min(), df["end_date"].max(), freq="D")
    dim_date = pd.DataFrame({"date": date_range})
    dim_date["date_key"] = dim_date["date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["year"] = dim_date["date"].dt.year
    dim_date["quarter"] = "Q" + dim_date["date"].dt.quarter.astype(str)
    dim_date["month_num"] = dim_date["date"].dt.month
    dim_date["month_name"] = dim_date["date"].dt.strftime("%b")
    dim_date["year_month"] = dim_date["date"].dt.strftime("%Y-%m")

    # Pre-aggregated monthly KPI summary
    kpi_monthly = (
        df.groupby("start_year_month", as_index=False)
        .agg(
            policies_issued=("policy_id", "count"),
            total_premium=("premium", "sum"),
            total_sum_assured=("sum_assured", "sum"),
            approved_claims_paid=("settled_claim_amount", "sum"),
            approved_claim_count=("claim_status", lambda s: int((s == "Approved").sum())),
            expired_policies=("is_expired", "sum"),
            renewed_policies=("is_renewed", "sum"),
        )
        .sort_values("start_year_month")
    )
    kpi_monthly["claim_ratio_pct"] = np.round(
        (kpi_monthly["approved_claims_paid"] / kpi_monthly["total_premium"]) * 100.0, 2
    )
    kpi_monthly["renewal_rate_pct"] = np.where(
        kpi_monthly["expired_policies"] > 0,
        np.round((kpi_monthly["renewed_policies"] / kpi_monthly["expired_policies"]) * 100.0, 2),
        np.nan,
    )

    # Pre-aggregated region x policy_type summary
    kpi_region_policy = (
        df.groupby(["region", "policy_type"], as_index=False)
        .agg(
            total_policies=("policy_id", "count"),
            total_premium=("premium", "sum"),
            avg_premium=("premium", "mean"),
            approved_claims_paid=("settled_claim_amount", "sum"),
            expired_policies=("is_expired", "sum"),
            renewed_policies=("is_renewed", "sum"),
        )
    )
    kpi_region_policy["total_premium"] = kpi_region_policy["total_premium"].round(2)
    kpi_region_policy["avg_premium"] = kpi_region_policy["avg_premium"].round(2)
    kpi_region_policy["approved_claims_paid"] = kpi_region_policy["approved_claims_paid"].round(2)
    kpi_region_policy["claim_ratio_pct"] = np.round(
        (kpi_region_policy["approved_claims_paid"] / kpi_region_policy["total_premium"]) * 100.0, 2
    )
    kpi_region_policy["renewal_rate_pct"] = np.where(
        kpi_region_policy["expired_policies"] > 0,
        np.round((kpi_region_policy["renewed_policies"] / kpi_region_policy["expired_policies"]) * 100.0, 2),
        np.nan,
    )

    fact_cols = [
        "policy_id",
        "customer_id",
        "agent_id",
        "policy_type",
        "premium",
        "sum_assured",
        "start_date",
        "end_date",
        "claim_amount",
        "settled_claim_amount",
        "claim_status",
        "region",
        "policy_tenure_days",
        "is_active",
        "is_expired",
        "is_renewed",
        "claim_ratio_pct",
        "start_year_month",
    ]
    fact_policies = df[fact_cols].copy()

    return {
        "fact_policies": fact_policies,
        "dim_customers": dim_customers,
        "dim_agents": dim_agents,
        "dim_date": dim_date,
        "kpi_monthly_summary": kpi_monthly,
        "kpi_region_policy_summary": kpi_region_policy,
    }


def export_csvs(tables: dict[str, pd.DataFrame], project_root: Path) -> None:
    """Write cleaned dataset and Power BI star-schema exports."""
    processed_path = project_root / "data" / "processed" / "insurance_policies_cleaned.csv"
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    tables["fact_policies"].to_csv(processed_path, index=False, date_format="%Y-%m-%d")

    exports_dir = project_root / "powerbi" / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(exports_dir / f"{name}.csv", index=False, date_format="%Y-%m-%d")


def load_to_postgres(tables: dict[str, pd.DataFrame], schema_path: Path) -> None:
    """Execute DDL schema.sql and load star-schema tables into PostgreSQL."""
    from dotenv import load_dotenv
    from sqlalchemy import create_engine, text

    load_dotenv()
    host = os.getenv("PGHOST", "localhost")
    port = os.getenv("PGPORT", "5432")
    database = os.getenv("PGDATABASE", "policy_analytics")
    user = os.getenv("PGUSER", "postgres")
    password = os.getenv("PGPASSWORD", "")

    conn_url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}"
    engine = create_engine(conn_url, future=True)

    schema_sql = schema_path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.execute(text(schema_sql))

    # Truncate in reverse dependency order for idempotent reloads
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE fact_policies, dim_customers, dim_agents RESTART IDENTITY CASCADE;"))

    tables["dim_customers"].to_sql("dim_customers", engine, if_exists="append", index=False, method="multi", chunksize=1000)
    tables["dim_agents"].to_sql("dim_agents", engine, if_exists="append", index=False, method="multi", chunksize=500)

    pg_fact_cols = [
        "policy_id",
        "customer_id",
        "agent_id",
        "policy_type",
        "premium",
        "sum_assured",
        "start_date",
        "end_date",
        "claim_amount",
        "settled_claim_amount",
        "claim_status",
        "region",
        "policy_tenure_days",
        "is_active",
        "is_expired",
        "is_renewed",
        "claim_ratio_pct",
    ]
    tables["fact_policies"][pg_fact_cols].to_sql(
        "fact_policies", engine, if_exists="append", index=False, method="multi", chunksize=1000
    )
    print(f"Loaded {len(tables['fact_policies']):,} policies into PostgreSQL ({database}@{host}:{port}).")


def compute_summary_metrics(df: pd.DataFrame, audit: dict[str, int]) -> dict[str, object]:
    """Compute portfolio-wide KPIs for audit logging and documentation verification."""
    total_premium = float(df["premium"].sum())
    total_approved_claims = float(df["settled_claim_amount"].sum())
    expired_count = int(df["is_expired"].sum())
    renewed_count = int(df["is_renewed"].sum())
    return {
        "audit": audit,
        "clean_policies": int(len(df)),
        "unique_customers": int(df["customer_id"].nunique()),
        "unique_agents": int(df["agent_id"].nunique()),
        "active_policies": int(df["is_active"].sum()),
        "expired_policies": expired_count,
        "renewed_policies": renewed_count,
        "total_premium": round(total_premium, 2),
        "total_sum_assured": round(float(df["sum_assured"].sum()), 2),
        "total_approved_claims": round(total_approved_claims, 2),
        "overall_claim_ratio_pct": round((total_approved_claims / total_premium) * 100.0, 2),
        "overall_renewal_rate_pct": round((renewed_count / expired_count) * 100.0, 2) if expired_count else 0.0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Policy Analytics ETL pipeline.")
    parser.add_argument(
        "--export-only",
        action="store_true",
        help="Clean data and export CSVs without connecting to PostgreSQL.",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[1]
    raw_csv = project_root / "data" / "raw" / "insurance_policies_raw.csv"
    schema_sql = project_root / "sql" / "schema.sql"

    df_clean, audit = load_and_clean_policies(raw_csv)
    tables = build_dimension_and_summary_tables(df_clean)
    export_csvs(tables, project_root)

    metrics = compute_summary_metrics(df_clean, audit)
    metrics_path = project_root / "data" / "processed" / "etl_metrics_summary.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print("ETL Summary:", json.dumps(metrics, indent=2))

    if not args.export_only:
        load_to_postgres(tables, schema_sql)


if __name__ == "__main__":
    main()
