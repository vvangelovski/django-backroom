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

    def test_every_title_is_in_a_page_header(self):
        folder = ROOT / "src/backroom/templates/backroom"
        for path in folder.rglob("*.html"):
            page = path.read_text()
            # card.html is for the pages without a menu, such as logging in.
            if "<h1" in page and path.name != "card.html":
                with self.subTest(path.name):
                    before = page[: page.index("<h1")]
                    self.assertIn('<div class="br-page-header', before)
