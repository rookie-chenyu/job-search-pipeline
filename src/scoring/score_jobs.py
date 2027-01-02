#!/usr/bin/env python3
"""
Keyword-based job scorer.

Scores jobs by matching title, location and description against the scoring
rules in config/settings.yaml.

Usage:
    python -m src.scoring.score_jobs
    python -m src.scoring.score_jobs --rescore
"""

import argparse
import logging
import os
import sqlite3

from src.config import find_word, load_config
from src.db import connect

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("score_jobs")

DB_PATH = os.getenv("DB_PATH", "./data/jobs.db")
SHOW_FROM = 20  # Jobs below this score are not shown


def score_job(title, location, description, rules):
    """Add up the points of every rule with a word in the job's text.

    Without any rules there is no ranking, so every job gets the lowest visible score.
    """
    if not rules:
        return SHOW_FROM
    text = f"{title or ''}\n{location or ''}\n{description or ''}"
    return sum(rule["points"] for rule in rules.values() if find_word(rule["words"], text))


def main():
    parser = argparse.ArgumentParser(description="Keyword-based job scorer")
    parser.add_argument("--db", default=DB_PATH, help="Path to SQLite database")
    parser.add_argument("--config", default=None, help="Settings file (default: config/settings.yaml)")
    parser.add_argument("--rescore", action="store_true", help="Re-score all jobs (not just unscored)")
    args = parser.parse_args()

    rules = load_config(args.config)["scoring"]["rules"]

    conn = connect(args.db)
    conn.row_factory = sqlite3.Row

    if args.rescore:
        rows = conn.execute("SELECT id, title, location, description FROM jobs").fetchall()
    else:
        rows = conn.execute("SELECT id, title, location, description FROM jobs WHERE score = 0 OR score IS NULL").fetchall()

    log.info("Scoring %d jobs...", len(rows))

    scored = 0
    above_threshold = 0

    for row in rows:
        s = score_job(row["title"], row["location"], row["description"], rules)
        conn.execute("UPDATE jobs SET score = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (s, row["id"]))
        scored += 1
        if s >= SHOW_FROM:
            above_threshold += 1

    conn.commit()
    conn.close()

    log.info("Scored %d jobs. %d above threshold (%d).", scored, above_threshold, SHOW_FROM)


if __name__ == "__main__":
    main()
