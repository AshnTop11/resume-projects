"""Generate a realistic synthetic insurance policy dataset with controlled data-quality quirks.

Outputs:
    data/raw/insurance_policies_raw.csv (~5,600 rows, yielding >5,400 clean policies after ETL)
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

RANDOM_SEED = 42
AS_OF_DATE = date(2026, 12, 15)

POLICY_CONFIG = {
    "Health": {
        "weight": 0.32,
        "premium_range": (850, 3800),
        "sum_assured_range": (50000, 300000),
        "claim_prob": 0.26,
        "severity_ratio": (0.15, 1.45),  # relative to premium
        "renewal_prob": 0.78,
        "term_days": 365,
    },
    "Auto": {
        "weight": 0.28,
        "premium_range": (600, 2400),
        "sum_assured_range": (15000, 75000),
        "claim_prob": 0.22,
        "severity_ratio": (0.25, 1.65),
        "renewal_prob": 0.72,
        "term_days": 365,
    },
    "Life": {
        "weight": 0.18,
        "premium_range": (1200, 6500),
        "sum_assured_range": (250000, 1500000),
        "claim_prob": 0.04,
        "severity_ratio": (3.5, 18.0),
        "renewal_prob": 0.86,
        "term_days": 365,
    },
    "Home": {
        "weight": 0.14,
        "premium_range": (900, 3500),
        "sum_assured_range": (150000, 600000),
        "claim_prob": 0.12,
        "severity_ratio": (0.40, 2.80),
        "renewal_prob": 0.81,
        "term_days": 365,
    },
    "Travel": {
        "weight": 0.08,
        "premium_range": (180, 750),
        "sum_assured_range": (10000, 50000),
        "claim_prob": 0.15,
        "severity_ratio": (0.20, 1.40),
        "renewal_prob": 0.54,
        "term_days": 180,
    },
}

REGIONS = ["North", "South", "East", "West", "Central"]
REGION_WEIGHTS = [0.22, 0.24, 0.18, 0.23, 0.13]

# Regional claim risk multipliers to create realistic geographic variance
REGION_CLAIM_MULT = {
    "North": 1.08,
    "South": 0.92,
    "East": 1.15,
    "West": 0.88,
    "Central": 1.02,
}


def build_agent_directory() -> dict[str, list[str]]:
    """Map each region to 8 dedicated agent IDs."""
    directory: dict[str, list[str]] = {}
    idx = 101
    for region in REGIONS:
        directory[region] = [f"AGT-{idx + offset}" for offset in range(8)]
        idx += 8
    return directory


def weighted_choice(rng: random.Random, options: list[str], weights: list[float]) -> str:
    return rng.choices(options, weights=weights, k=1)[0]


def simulate_claim(
    rng: random.Random,
    policy_type: str,
    region: str,
    premium: float,
    sum_assured: float,
    start_dt: date,
) -> tuple[str | float, str]:
    """Return (claim_amount, claim_status) with seasonal and regional risk dynamics."""
    cfg = POLICY_CONFIG[policy_type]
    seasonal_mult = 1.15 if start_dt.month in (11, 12, 1, 2) else 0.95
    effective_prob = min(0.65, cfg["claim_prob"] * REGION_CLAIM_MULT[region] * seasonal_mult)

    if rng.random() > effective_prob:
        return 0.0, "No Claim"

    status_roll = rng.random()
    if status_roll < 0.74:
        claim_status = "Approved"
    elif status_roll < 0.88:
        claim_status = "Pending"
    else:
        claim_status = "Rejected"

    if claim_status == "Rejected":
        return 0.0, "Rejected"

    low_r, high_r = cfg["severity_ratio"]
    raw_claim = premium * rng.uniform(low_r, high_r)
    # Cap claim at 85% of sum assured for realism
    capped_claim = min(raw_claim, sum_assured * 0.85)
    return round(capped_claim, 2), claim_status


def generate_policies(target_clean_policies: int = 5510) -> list[dict[str, object]]:
    """Generate primary policies and realistic multi-year renewals."""
    rng = random.Random(RANDOM_SEED)
    agent_dir = build_agent_directory()
    policy_types = list(POLICY_CONFIG.keys())
    policy_weights = [POLICY_CONFIG[p]["weight"] for p in policy_types]

    rows: list[dict[str, object]] = []
    policy_seq = 100001
    customer_seq = 10001

    date_start = date(2023, 1, 1)
    date_end = date(2026, 10, 31)
    span_days = (date_end - date_start).days

    while len(rows) < target_clean_policies:
        customer_id = f"CUST-{customer_seq}"
        customer_seq += 1

        region = weighted_choice(rng, REGIONS, REGION_WEIGHTS)
        policy_type = weighted_choice(rng, policy_types, policy_weights)
        cfg = POLICY_CONFIG[policy_type]

        # Agents in a region have slight skew (top performers close more deals)
        agents = agent_dir[region]
        agent_weights = [1.5, 1.35, 1.2, 1.05, 1.0, 0.85, 0.75, 0.65]
        agent_id = weighted_choice(rng, agents, agent_weights)

        start_dt = date_start + timedelta(days=rng.randint(0, span_days))
        term_days = cfg["term_days"]
        end_dt = start_dt + timedelta(days=term_days)

        prem_low, prem_high = cfg["premium_range"]
        sa_low, sa_high = cfg["sum_assured_range"]
        premium = round(rng.uniform(prem_low, prem_high), 2)
        sum_assured = round(rng.uniform(sa_low, sa_high), -2)

        claim_amount, claim_status = simulate_claim(
            rng, policy_type, region, premium, sum_assured, start_dt
        )

        rows.append(
            {
                "policy_id": f"POL-{policy_seq}",
                "customer_id": customer_id,
                "policy_type": policy_type,
                "premium": premium,
                "sum_assured": sum_assured,
                "start_date": start_dt.isoformat(),
                "end_date": end_dt.isoformat(),
                "claim_amount": claim_amount,
                "claim_status": claim_status,
                "region": region,
                "agent_id": agent_id,
            }
        )
        policy_seq += 1

        # Simulate renewals for expired policies (up to 3 terms)
        current_end = end_dt
        current_premium = premium
        current_status = claim_status
        term_count = 1
        while current_end <= AS_OF_DATE and term_count < 3 and len(rows) < target_clean_policies:
            # Rejected claims lower renewal propensity noticeably
            base_renew = cfg["renewal_prob"]
            if current_status == "Rejected":
                base_renew *= 0.45
            elif current_status == "Approved":
                base_renew *= 0.96

            if rng.random() > base_renew:
                break

            gap_days = rng.randint(0, 28)
            next_start = current_end + timedelta(days=gap_days)
            if next_start > AS_OF_DATE:
                break

            next_end = next_start + timedelta(days=term_days)
            # Modest annual premium inflation (2% to 7%)
            current_premium = round(current_premium * rng.uniform(1.02, 1.07), 2)
            claim_amount, current_status = simulate_claim(
                rng, policy_type, region, current_premium, sum_assured, next_start
            )

            rows.append(
                {
                    "policy_id": f"POL-{policy_seq}",
                    "customer_id": customer_id,
                    "policy_type": policy_type,
                    "premium": current_premium,
                    "sum_assured": sum_assured,
                    "start_date": next_start.isoformat(),
                    "end_date": next_end.isoformat(),
                    "claim_amount": claim_amount,
                    "claim_status": current_status,
                    "region": region,
                    "agent_id": agent_id,
                }
            )
            policy_seq += 1
            current_end = next_end
            term_count += 1

    return rows


def inject_realistic_anomalies(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Inject controlled raw data issues for the Pandas ETL pipeline to clean."""
    rng = random.Random(RANDOM_SEED + 1)
    dirty_rows = [dict(r) for r in rows]

    # 1. Mixed casing & whitespace in ~65 rows
    for idx in rng.sample(range(len(dirty_rows)), 65):
        dirty_rows[idx]["region"] = f"  {str(dirty_rows[idx]['region']).lower()} "
        dirty_rows[idx]["policy_type"] = str(dirty_rows[idx]["policy_type"]).upper()
        dirty_rows[idx]["claim_status"] = f" {str(dirty_rows[idx]['claim_status']).lower()}"

    # 2. Missing claim_amount on ~50 'No Claim' rows
    no_claim_indices = [
        i for i, r in enumerate(dirty_rows) if str(r["claim_status"]).strip().lower() == "no claim"
    ]
    for idx in rng.sample(no_claim_indices, min(50, len(no_claim_indices))):
        dirty_rows[idx]["claim_amount"] = ""

    # 3. ~12 corrupted rows (negative premium or inverted dates) to quarantine
    for idx in rng.sample(range(len(dirty_rows)), 6):
        dirty_rows[idx]["premium"] = -abs(float(dirty_rows[idx]["premium"]))
    for idx in rng.sample(range(len(dirty_rows)), 6):
        dirty_rows[idx]["start_date"], dirty_rows[idx]["end_date"] = (
            dirty_rows[idx]["end_date"],
            dirty_rows[idx]["start_date"],
        )

    # 4. ~75 exact duplicate rows
    duplicates = [dict(dirty_rows[i]) for i in rng.sample(range(len(dirty_rows)), 75)]
    dirty_rows.extend(duplicates)
    rng.shuffle(dirty_rows)
    return dirty_rows


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    raw_path = project_root / "data" / "raw" / "insurance_policies_raw.csv"
    raw_path.parent.mkdir(parents=True, exist_ok=True)

    clean_seed_rows = generate_policies(target_clean_policies=5510)
    raw_rows = inject_realistic_anomalies(clean_seed_rows)

    fieldnames = [
        "policy_id",
        "customer_id",
        "policy_type",
        "premium",
        "sum_assured",
        "start_date",
        "end_date",
        "claim_amount",
        "claim_status",
        "region",
        "agent_id",
    ]

    with raw_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(raw_rows)

    print(f"Generated {len(raw_rows):,} raw rows -> {raw_path}")


if __name__ == "__main__":
    main()
