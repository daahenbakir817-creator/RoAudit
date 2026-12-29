"""Keep the documentation in step with the code."""

import re
import tomllib
import unittest
from pathlib import Path

from roaudit import __version__
from roaudit.engine import CATALOG

ROOT = Path(__file__).resolve().parents[1]
PAGES = [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]


class DocumentationTests(unittest.TestCase):
    def test_every_rule_is_documented_with_its_current_labels(self):
        text = (ROOT / "docs/rules.md").read_text("utf-8")
        readme = (ROOT / "README.md").read_text("utf-8")
        for code, rule in CATALOG.items():
            with self.subTest(rule=code):
                self.assertIn(f"\n## {code}\n", text)
                self.assertIn(f"docs/rules.md#{code.lower()}", readme)
                labels = [
                    rule["name"],
                    *(rule[k].capitalize() for k in ("severity", "confidence", "effort")),
                ]
                self.assertIn(f"| [{code}](#{code.lower()}) | " + " | ".join(labels) + " |", text)
        self.assertEqual(set(re.findall(r"^## (RA\d+)$", text, re.M)), set(CATALOG))

    def test_local_links_exist(self):
        for page in PAGES:
            for link in re.findall(r"\]\((?!https?:|mailto:|#)([^)#\s]+)", page.read_text("utf-8")):
                with self.subTest(page=page.name, link=link):
                    self.assertTrue((page.parent / link).exists())

    def test_versions_agree(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
        self.assertEqual(project["version"], __version__)
