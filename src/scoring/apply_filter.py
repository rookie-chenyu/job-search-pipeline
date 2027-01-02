#!/usr/bin/env python3
"""
Two-layer job filter for the automated job search pipeline.

Layer 1: Hard title blocks (seniority, contract type, level)
Layer 2: Profile relevance gate (must match one of your job titles or relevant words)

Jobs that fail either layer get status='filtered_out' and won't be auto-applied.
The words come from the 'filters' section of config/settings.yaml.

Usage:
    python -m src.scoring.apply_filter
    python -m src.scoring.apply_filter --db ./data/jobs.db
"""

import argparse
import os
import re
import sqlite3

from src.config import find_word, load_config
from src.db import connect

DB_PATH = os.getenv("DB_PATH", "./data/jobs.db")

# "(Senior)" or "(Lead)" in parens = flexible posting, OK
SENIORITY_EXCEPTION = re.compile(r'\((?:senior|lead|sr\.?)\)', re.IGNORECASE)


def check_hard_blocks(title, filters):
    """Layer 1. Return (blocked: bool, reason: str)."""
    # A combined posting such as "Senior Scientist / Associate Director" is kept
    # when it also offers one of the levels in keep_levels.
    flexible = SENIORITY_EXCEPTION.search(title) or find_word(filters.get("keep_levels"), title)
    if not filters["allow_senior_roles"] and not flexible:
        if find_word(filters.get("senior_words"), title):
            return True, "seniority"
    if not filters["allow_contract_roles"] and find_word(filters.get("contract_words"), title):
        return True, "contract"
    if not filters["allow_internships"] and find_word(filters.get("internship_words"), title):
        return True, "junior"
    return False, ""


def check_profile_relevance(title, filters, job_titles):
    """Layer 2. Return (relevant: bool, matching word or reason)."""
    searched = find_word(job_titles, title)
    if searched:
        return True, searched
    if find_word(filters.get("never_show"), title):
        return False, "irrelevant_role"
    relevant_words = filters.get("relevant_words")
    if not relevant_words:
        return True, ""
    match = find_word(relevant_words, title)
    return (True, match) if match else (False, "no_cluster_match")


def main():
    parser = argparse.ArgumentParser(description="Two-layer job filter")
    parser.add_argument("--db", default=os.getenv("DB_PATH", "./data/jobs.db"),
                        help="Path to SQLite database")
    parser.add_argument("--config", default=None, help="Settings file (default: config/settings.yaml)")
    args = parser.parse_args()

    config = load_config(args.config)
    filters = config["filters"]
    job_titles = config["search"]["job_titles"]

    conn = connect(args.db)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        "SELECT id, title, company, location, score, source, status FROM jobs "
        "WHERE score >= 20 AND status IN ('new', 'filtered_out')"
    ).fetchall()

    print(f"[INFO] Checking {len(rows)} jobs with score >= 20")

    stats = {
        "eligible": 0,
        "blocked_seniority": 0,
        "blocked_contract": 0,
        "blocked_junior": 0,
        "blocked_irrelevant": 0,
        "blocked_no_cluster": 0,
    }

    blocked_examples = {"seniority": [], "irrelevant": [], "no_cluster": []}
    eligible_jobs = []

    for row in rows:
        title = row["title"] or ""

        blocked, reason = check_hard_blocks(title, filters)
        if blocked:
            stats[f"blocked_{reason}"] += 1
            if reason == "seniority" and len(blocked_examples["seniority"]) < 8:
                blocked_examples["seniority"].append(
                    f"  {row['score']:4d} | {row['title'][:60]}"
                )
            conn.execute(
                "UPDATE jobs SET status = 'filtered_out' WHERE id = ?", (row["id"],)
            )
            continue

        relevant, info = check_profile_relevance(title, filters, job_titles)
        if not relevant:
            if info == "irrelevant_role":
                stats["blocked_irrelevant"] += 1
                if len(blocked_examples["irrelevant"]) < 10:
                    blocked_examples["irrelevant"].append(
                        f"  {row['score']:4d} | {row['title'][:60]}"
                    )
            else:
                stats["blocked_no_cluster"] += 1
                if len(blocked_examples["no_cluster"]) < 15:
                    blocked_examples["no_cluster"].append(
                        f"  {row['score']:4d} | {row['title'][:60]}"
                    )
            conn.execute(
                "UPDATE jobs SET status = 'filtered_out' WHERE id = ?", (row["id"],)
            )
            continue

        stats["eligible"] += 1
        eligible_jobs.append(row)
        if row["status"] == "filtered_out":
            conn.execute(
                "UPDATE jobs SET status = 'new' WHERE id = ?", (row["id"],)
            )

    conn.commit()

    total_blocked = sum(v for k, v in stats.items() if k.startswith("blocked_"))
    print(f"\n{'='*70}")
    print(f"FILTER RESULTS")
    print(f"{'='*70}")
    print(f"  Total checked:        {len(rows)}")
    print(f"  ELIGIBLE for apply:   {stats['eligible']}")
    print(f"  BLOCKED total:        {total_blocked}")
    print(f"    - Seniority/Lead:   {stats['blocked_seniority']}")
    print(f"    - Contract type:    {stats['blocked_contract']}")
    print(f"    - Too junior:       {stats['blocked_junior']}")
    print(f"    - Irrelevant role:  {stats['blocked_irrelevant']}")
    print(f"    - Not relevant:     {stats['blocked_no_cluster']}")

    if blocked_examples["seniority"]:
        print(f"\n[BLOCKED: Seniority/Lead examples]")
        for ex in blocked_examples["seniority"]:
            print(ex)

    if blocked_examples["irrelevant"]:
        print(f"\n[BLOCKED: Irrelevant role examples]")
        for ex in blocked_examples["irrelevant"]:
            print(ex)

    if blocked_examples["no_cluster"]:
        print(f"\n[BLOCKED: Not in relevant_words - REVIEW THESE]")
        for ex in blocked_examples["no_cluster"]:
            print(ex)

    eligible_sorted = sorted(eligible_jobs, key=lambda r: r["score"], reverse=True)
    print(f"\n[TOP 30 ELIGIBLE JOBS]")
    for r in eligible_sorted[:30]:
        print(
            f"  {r['score']:4d} | {r['source']:10s} | {r['title'][:55]:55s} | {r['company'][:25]}"
        )

    premium = sum(1 for r in eligible_sorted if r["score"] >= 150)
    standard = sum(1 for r in eligible_sorted if 80 <= r["score"] < 150)
    low = sum(1 for r in eligible_sorted if 20 <= r["score"] < 80)
    print(f"\n[ELIGIBLE TIERS]")
    print(f"  Premium (150+):    {premium}")
    print(f"  Standard (80-149): {standard}")
    print(f"  Low (20-79):       {low}")

    conn.close()
    print(f"\n[DONE] {stats['eligible']} jobs ready for auto-apply")


if __name__ == "__main__":
    main()
