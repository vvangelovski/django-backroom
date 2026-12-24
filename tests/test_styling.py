"""The classes and variables that docs/guides/styling.md promises to projects."""

import re
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).parents[1]


class StylingTests(TestCase):
    def test_what_the_guide_promises_is_there(self):
        guide = (ROOT / "docs/guides/styling.md").read_text()
        folder = ROOT / "src/backroom"
        styles = (folder / "static/backroom/app.css").read_text()
        files = [*folder.rglob("templates/**/*.html"), *folder.glob("*.py")]
        pages = "".join(path.read_text() for path in files)
        rows = re.findall(r"^\| (`.*?) \|", guide, re.M)
        names = {name for row in rows for name in re.findall(r"`(-*br-[\w-]+)`", row)}
        self.assertGreater(len(names), 40)
        # On pages of a project's own, for which there's no need in ours.
        unused = {"br-label-danger", "br-label-info", "br-label-success"}
        unused |= {"br-label-warning", "br-message-warning", "br-message-success"}
        for name in sorted(names):
            with self.subTest(name):
                self.assertRegex(styles, rf"{re.escape(name)}(?![\w-])")
                if not name.startswith("--") and name not in unused:
                    self.assertRegex(pages, rf"\b{name}(?![\w-])")
