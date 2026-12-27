import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).parent.parent


class VersionTests(SimpleTestCase):
    def test_the_version_to_install(self):
        """A release changes it in both places. The README names none."""
        settings = (ROOT / "pyproject.toml").read_text("utf-8")
        version = re.search(r'^version = "(.+)"$', settings, re.MULTILINE)[1]
        guide = (ROOT / "docs/guides/moving-over.md").read_text("utf-8")
        self.assertIn(f"`django-backroom=={version}`", guide)
        self.assertNotIn(version, (ROOT / "README.md").read_text("utf-8"))


class BadgeTests(SimpleTestCase):
    def test_versions_of_django(self):
        """The badge has them as text. The others ask PyPI or GitHub."""
        settings = (ROOT / "pyproject.toml").read_text("utf-8")
        versions = re.findall(r'"Framework :: Django :: (\d+\.\d+)"', settings)
        readme = (ROOT / "README.md").read_text("utf-8")
        self.assertIn(f"badge/Django-{versions[0]}_to_{versions[-1]}-", readme)
