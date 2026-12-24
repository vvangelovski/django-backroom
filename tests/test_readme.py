import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).parent.parent


class BadgeTests(SimpleTestCase):
    def test_versions_of_django(self):
        """The badge has them as text. The others ask PyPI or GitHub."""
        settings = (ROOT / "pyproject.toml").read_text("utf-8")
        versions = re.findall(r'"Framework :: Django :: (\d+\.\d+)"', settings)
        readme = (ROOT / "README.md").read_text("utf-8")
        self.assertIn(f"badge/Django-{versions[0]}_to_{versions[-1]}-", readme)
