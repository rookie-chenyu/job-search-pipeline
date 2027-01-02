"""Loads the one settings file that every step reads.

Your private copy is config/settings.yaml. Until it exists, the template
config/example.yaml is used.
"""

import logging
import os
import re
import sys
from functools import lru_cache

import yaml

log = logging.getLogger("config")

SETTINGS_PATH = "./config/settings.yaml"
TEMPLATE_PATH = "./config/example.yaml"


def load_config(path=None):
    """Load and check the settings. Exits with a readable message on mistakes."""
    path = path or os.getenv("CONFIG_PATH")
    if not path:
        path = SETTINGS_PATH if os.path.exists(SETTINGS_PATH) else TEMPLATE_PATH
        if path == TEMPLATE_PATH:
            log.warning("No %s yet, using the example settings.", SETTINGS_PATH)
    try:
        # utf-8-sig also accepts files saved by Windows Notepad.
        with open(path, encoding="utf-8-sig") as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        sys.exit(f"Settings file not found: {path}")
    except yaml.YAMLError as e:
        sys.exit(f"{path} has a typing mistake. Check the spaces and quotes near:\n{e}")
    _check(config, path)
    return config


def _check(config, path):
    def fail(message):
        sys.exit(f"Problem in {path}: {message}\nCompare it with {TEMPLATE_PATH}.")

    def is_words(value):
        return isinstance(value, list) and all(isinstance(word, str) and word.strip() for word in value)

    if not isinstance(config, dict):
        fail("the file is empty or not in the expected layout.")
    for section in ("search", "filters", "scoring"):
        if not isinstance(config.get(section), dict):
            fail(f"the '{section}' section is missing. It may be a copy of the older layout.")

    search, filters, rules = config["search"], config["filters"], config["scoring"].get("rules") or {}
    config["scoring"]["rules"] = rules
    if not search.get("job_titles") or not is_words(search["job_titles"]):
        fail("'job_titles' needs at least one title, each on its own line in quotes.")
    if not is_words(search.get("locations") or []):
        fail("'locations' must be a list of places in quotes.")
    for name in ("radius_km", "results_per_search"):
        if type(search.get(name)) is not int or search[name] < 0:
            fail(f"'{name}' must be a whole number.")

    for name in ("allow_senior_roles", "allow_internships", "allow_contract_roles"):
        if not isinstance(filters.get(name), bool):
            fail(f"'{name}' must be true or false.")
    for name in ("senior_words", "internship_words", "contract_words", "never_show", "relevant_words",
                 "keep_levels"):
        if not is_words(filters.get(name) or []):
            fail(f"'{name}' must be a list of words in quotes.")

    if not isinstance(rules, dict):
        fail("'rules' under 'scoring' must be a list of named rules, or empty.")
    for name, rule in rules.items():
        if not isinstance(rule, dict) or type(rule.get("points")) is not int or not is_words(rule.get("words")):
            fail(f"scoring rule '{name}' needs 'points' (a whole number) and 'words' (a list in quotes).")


@lru_cache(maxsize=None)
def _pattern(word):
    """Whole-word match. A trailing * matches any ending; spaces and hyphens are interchangeable."""
    word = word.strip().lower()
    prefix = word.endswith("*")
    parts = [re.escape(part) for part in re.split(r"[\s-]+", word.rstrip("*").strip())]
    return re.compile(r"(?<!\w)" + r"[\s-]*".join(parts) + ("" if prefix else r"(?!\w)"))


def find_word(words, text):
    """Return the first entry of `words` found in `text`, or None."""
    text = (text or "").lower()
    return next((word for word in words or [] if _pattern(word).search(text)), None)
