"""The settings file controls searching, filtering and scoring."""

import copy
import os
import tempfile
import unittest

import yaml

from src.config import TEMPLATE_PATH, find_word, load_config
from src.scoring.apply_filter import check_hard_blocks, check_profile_relevance
from src.scoring.llm_scorer import INTERNSHIP_RULE, SCORING_PROMPT
from src.scoring.score_jobs import SHOW_FROM, score_job


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.config = load_config(TEMPLATE_PATH)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "settings.yaml")

    def save(self, text, encoding="utf-8"):
        with open(self.path, "w", encoding=encoding) as f:
            f.write(text)

    def assert_rejected(self, text, hint):
        self.save(text)
        with self.assertRaises(SystemExit) as error:
            load_config(self.path)
        self.assertIn(hint, str(error.exception))

    def test_notepad_file_loads(self):
        self.save(yaml.safe_dump(self.config), encoding="utf-8-sig")
        self.assertEqual(load_config(self.path), self.config)

    def test_mistakes_are_explained(self):
        self.assert_rejected("search:\n\t- x", "typing mistake")
        self.assert_rejected("queries: {}", "older layout")
        for change, hint in [
            (lambda c: c["search"].update(job_titles=[]), "job_titles"),
            (lambda c: c["search"].update(locations="Berlin"), "locations"),
            (lambda c: c["filters"].update(allow_internships="maybe"), "allow_internships"),
            (lambda c: c["scoring"]["rules"].update(mine={"points": 50}), "mine"),
        ]:
            config = copy.deepcopy(self.config)
            change(config)
            self.assert_rejected(yaml.safe_dump(config), hint)

    def test_word_matching(self):
        self.assertIsNone(find_word(["intern"], "International Sales"))
        self.assertEqual(find_word(["automat*"], "Automatisierung"), "automat*")
        self.assertTrue(find_word(["no code"], "No-Code Specialist"))
        self.assertTrue(find_word(["C++"], "Developer C++ (m/w/d)"))

    def test_internship_switch(self):
        filters = self.config["filters"]
        self.assertEqual(check_hard_blocks("Werkstudent Data", filters), (True, "junior"))
        filters["allow_internships"] = True
        self.assertEqual(check_hard_blocks("Werkstudent Data", filters), (False, ""))
        self.assertNotIn("Werkstudent", INTERNSHIP_RULE.sub("", SCORING_PROMPT))
        self.assertIn("PENALTY SIGNALS", INTERNSHIP_RULE.sub("", SCORING_PROMPT))

    def test_combined_title_is_kept_for_wanted_level(self):
        filters = self.config["filters"]
        title = "Analyst / Associate Director"
        self.assertEqual(check_hard_blocks(title, filters), (True, "seniority"))
        filters["keep_levels"] = ["analyst"]
        self.assertEqual(check_hard_blocks(title, filters), (False, ""))
        self.assertEqual(check_hard_blocks("Associate Director", filters), (True, "seniority"))
        self.assertEqual(check_hard_blocks("Analyst Intern", filters), (True, "junior"))

    def test_searched_title_is_always_relevant(self):
        filters = self.config["filters"]
        self.assertFalse(check_profile_relevance("Accountant", filters, [])[0])
        self.assertTrue(check_profile_relevance("Accountant", filters, ["Accountant"])[0])

    def test_empty_rules_show_every_job(self):
        self.config["scoring"] = {"rules": None}
        self.save(yaml.safe_dump(self.config))
        rules = load_config(self.path)["scoring"]["rules"]
        self.assertEqual(score_job("Analyst", "", "", rules), SHOW_FROM)

    def test_score_includes_location(self):
        rules = {"city": {"points": 50, "words": ["munich"]}, "skill": {"points": 30, "words": ["sql"]}}
        self.assertEqual(score_job("Analyst", "Munich", "SQL and more SQL", rules), 80)


if __name__ == "__main__":
    unittest.main()
