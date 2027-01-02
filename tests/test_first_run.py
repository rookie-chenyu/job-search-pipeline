"""One job from scraper to dashboard, without network access.

Run: python -m unittest discover tests
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import HTTPServer
from unittest import mock
from urllib.request import ProxyHandler, build_opener

from src.db import connect
from src.pipeline.dashboard import DashboardHandler
from src.scrapers import arbeitsagentur_scraper as scraper

ITEM = {"stellenangebotsTitel": "Data Analyst", "firma": "Example GmbH", "referenznummer": "10001-1-S",
        "stellenlokationen": [{"adresse": {"ort": "Berlin"}}]}


class FirstRunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.db = os.path.join(folder.name, "new folder", "jobs.db")

    def run_step(self, module):
        # A legacy text encoding reproduces the default on Windows.
        env = {**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "utf-8",
               "CONFIG_PATH": "config/example.yaml"}
        subprocess.run([sys.executable, "-m", module, "--db", self.db],
                       check=True, capture_output=True, env=env)

    def test_job_reaches_dashboard(self):
        job = scraper.parse_job(ITEM, "Data Analyst")
        self.assertEqual((job["company"], job["location"]), ("Example GmbH", "Berlin"))
        with mock.patch.object(scraper.time, "sleep"):
            describe = mock.Mock(return_value="Homeoffice möglich")
            self.assertEqual(scraper.save_to_db([job], self.db, describe), (1, 0))
            self.assertEqual(scraper.save_to_db([job], self.db, describe), (0, 1))
        describe.assert_called_once_with("10001-1-S")

        self.run_step("src.scoring.score_jobs")
        self.run_step("src.scoring.apply_filter")

        handler = type("Handler", (DashboardHandler,), {"db_path": self.db, "log_message": lambda *a: None})
        server = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/api/jobs?status=new&min_score=20"
        with build_opener(ProxyHandler({})).open(url) as resp:
            jobs = json.load(resp)["jobs"]
        self.assertEqual([(j["title"], j["score"]) for j in jobs], [("Data Analyst", 200)])

    def test_old_database_is_upgraded_and_keeps_its_jobs(self):
        os.makedirs(os.path.dirname(self.db))
        old = sqlite3.connect(self.db)
        old.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT, company TEXT)")
        old.execute("INSERT INTO jobs (title, company) VALUES ('Old job', 'Example GmbH')")
        old.commit()
        old.close()

        conn = connect(self.db)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT title, description, career_url FROM jobs").fetchall(),
                         [("Old job", None, None)])


if __name__ == "__main__":
    unittest.main()
