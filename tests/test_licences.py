import re
from pathlib import Path

from django.test import SimpleTestCase

import backroom

PACKAGE = Path(backroom.__file__).parent
VENDOR = PACKAGE / "static/backroom/vendor"
REPOSITORY = Path(__file__).parent.parent


class LicenceTests(SimpleTestCase):
    """Whatever we ship from others has to come with its licence."""

    def test_each_file_is_listed_with_a_licence_that_is_there(self):
        text = (VENDOR / "README.md").read_text("utf-8")
        rows = [line for line in text.splitlines() if line.startswith("| ")]
        for path in VENDOR.iterdir():
            if path.suffix in (".js", ".css") or path.is_dir():
                name = f"`{path.name}/`" if path.is_dir() else f"`{path.name}`"
                self.assertTrue(any(name in row for row in rows), path.name)
        listed = set(re.findall(r"`([\w./]+(?:\.LICENSE|\.txt))`", text))
        for name in listed:
            self.assertTrue((VENDOR / name).is_file(), name)
        self.assertEqual(
            {name for name in listed if "/" not in name},
            {path.name for path in VENDOR.glob("*.LICENSE")},
        )

    def test_the_package_names_each_licence(self):
        project = (REPOSITORY / "pyproject.toml").read_text("utf-8")
        told = re.search(r'^license = "(.+)"$', project, re.M).group(1).split(" AND ")
        text = (VENDOR / "README.md").read_text("utf-8")
        # Such as "ISC and MIT, `icons.LICENSE`".
        found = re.findall(r"(?:(\S+) and )?(\S+), `[\w./]+(?:\.LICENSE|\.txt)`", text)
        self.assertEqual(
            sorted(told),
            sorted({"MIT", *(name for row in found for name in row if name)}),
        )

    def test_the_package_comes_with_each_licence(self):
        project = (REPOSITORY / "pyproject.toml").read_text("utf-8")
        patterns = re.search(
            r"^license-files = \[(.+?)^\]", project, re.M | re.S
        ).group(1)
        told = {
            path
            for name in re.findall(r'"(.+)"', patterns)
            for path in REPOSITORY.glob(name)
        }
        source = REPOSITORY / "src/backroom"
        there = {
            *source.rglob("*LICENSE*"),
            *source.rglob("OFL*.txt"),
            REPOSITORY / "LICENSE",
        }
        self.assertEqual(told, there)
