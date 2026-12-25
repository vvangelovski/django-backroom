"""The code in docs/guides/turbo.md is that of examples/shop/desk, which is tested."""

import re
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).parents[1]
# Shows what a frame and a stream are, before any example.
EXPLAINED = "## The three parts"


class TurboGuideTests(TestCase):
    def test_code_is_what_the_example_has(self):
        guide = (ROOT / "docs/guides/turbo.md").read_text("utf-8")
        start, end = guide.index(EXPLAINED), guide.index("### Before you start")
        guide = guide[:start] + guide[end:]
        files = [
            " ".join(path.read_text("utf-8").split())
            for path in (ROOT / "examples/shop/desk").rglob("*")
            if path.suffix in {".py", ".html", ".js"}
        ]
        blocks = re.findall(
            r"^```(python|html\+django|js)\n(.*?)^```", guide, re.S | re.M
        )
        self.assertGreater(len(blocks), 25)
        for _language, block in blocks:
            # The first line can name the file, and "..." stands for what's left out.
            block = re.sub(r"\A(\{# desk/.*? #\}|// desk/.*)\n", "", block)
            for part in re.split(r"^ *\.\.\.,?$", block, flags=re.M):
                with self.subTest(part.strip()[:200]):
                    code = " ".join(part.split())
                    self.assertTrue(any(code in file for file in files))
