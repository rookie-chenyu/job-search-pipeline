#!/usr/bin/env python3
"""
Arbeitsagentur (German Federal Employment Agency) job scraper.

Uses the public REST API to search for jobs and stores results in SQLite.

Usage:
    python -m src.scrapers.arbeitsagentur_scraper
    python -m src.scrapers.arbeitsagentur_scraper --queries "Data Analyst" --location Berlin --limit 25
"""

import argparse
import base64
import json
import logging
import os
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import quote, quote_plus

from src.db import connect

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("arbeitsagentur")

DB_PATH = os.getenv("DB_PATH", "./data/jobs.db")

API_ROOT = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc"
API_KEY = "jobboerse-jobsuche"  # Public key used by the job site itself, not a secret
MAX_RETRIES = 3


def api_get(url):
    """GET a JSON document from the API. Returns None on failure."""
    req = Request(url, headers={"X-API-Key": API_KEY, "User-Agent": "Mozilla/5.0"})
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except HTTPError as e:
            if e.code == 429 and attempt < MAX_RETRIES:
                log.warning("Rate limited, waiting 30s...")
                time.sleep(30)
                continue
            log.error("API error %d for %s", e.code, url)
            return None
        except Exception as e:
            log.error("Request failed for %s: %s", url, e)
            return None


def search_jobs(query, location="", page=1, size=25):
    """Search jobs via the Arbeitsagentur API."""
    url = f"{API_ROOT}/v6/jobs?was={quote_plus(query)}&page={page}&size={size}&pav=false"
    if location:
        url += f"&wo={quote_plus(location)}"
    return api_get(url)


def fetch_description(refnr):
    """Fetch the full description of one job by its reference number."""
    code = quote(base64.b64encode(refnr.encode()).decode(), safe="")
    details = api_get(f"{API_ROOT}/v4/jobdetails/{code}") or {}
    return details.get("stellenangebotsBeschreibung") or ""


def parse_job(item, query):
    """Convert one API search result into a row for the jobs table."""
    refnr = item.get("referenznummer") or ""
    places = [(place.get("adresse") or {}).get("ort") for place in item.get("stellenlokationen") or []]
    return {
        "refnr": refnr,
        "title": item.get("stellenangebotsTitel") or item.get("hauptberuf") or "",
        "company": item.get("firma") or "Unknown",
        "location": ", ".join(dict.fromkeys(place for place in places if place)),
        "url": f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}" if refnr else "",
        "query": query,
    }


def save_to_db(jobs, db_path, describe=None):
    """Save jobs to SQLite. Returns (inserted, skipped).

    `describe(refnr)` is called for new jobs only, so repeat runs do not
    download descriptions that are already stored.
    """
    conn = connect(db_path)
    inserted = 0
    skipped = 0

    for job in jobs:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO jobs (title, company, location, url, source, search_query) VALUES (?, ?, ?, ?, ?, ?)",
            (job["title"], job["company"], job.get("location", ""), job.get("url", ""), "arbeitsagentur", job.get("query", "")),
        )
        if cursor.rowcount == 0:
            skipped += 1
            continue
        inserted += 1
        if describe and job.get("refnr"):
            description = describe(job["refnr"])
            if description:
                conn.execute("UPDATE jobs SET description = ? WHERE id = ?", (description, cursor.lastrowid))
            time.sleep(0.5)
        conn.commit()

    conn.commit()
    conn.close()
    return inserted, skipped


def main():
    parser = argparse.ArgumentParser(description="Arbeitsagentur job scraper")
    parser.add_argument("--db", default=DB_PATH, help="Path to SQLite database")
    parser.add_argument("--queries", nargs="+", default=["Data Analyst", "AI Specialist", "Business Analyst"],
                        help="Search queries")
    parser.add_argument("--location", default="", help="City or region, e.g. Berlin (default: all of Germany)")
    parser.add_argument("--limit", type=int, default=25, help="Results per query")
    args = parser.parse_args()

    all_jobs = []
    failed = 0

    for query in args.queries:
        log.info("Searching: %s", query)
        result = search_jobs(query, location=args.location, size=args.limit)
        if result is None:
            failed += 1
            continue

        found = [parse_job(item, query) for item in result.get("ergebnisliste") or []]
        all_jobs.extend(job for job in found if job["title"])
        log.info("  Found %d jobs for '%s'", len(found), query)
        time.sleep(1)

    if failed == len(args.queries):
        log.error("Every search failed. See the errors above.")
        sys.exit(1)

    if all_jobs:
        log.info("Saving jobs and downloading descriptions of new ones...")
        inserted, skipped = save_to_db(all_jobs, args.db, describe=fetch_description)
        log.info("Total: %d new, %d duplicates (from %d scraped)", inserted, skipped, len(all_jobs))
    else:
        log.warning("No jobs found")


if __name__ == "__main__":
    main()
