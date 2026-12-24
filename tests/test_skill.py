import re
from pathlib import Path

from django.test import SimpleTestCase

import backroom

SKILL = Path(backroom.__file__).parent / ".agents/skills/django-backroom/SKILL.md"
REPOSITORY = Path(__file__).parent.parent


class SkillTests(SimpleTestCase):
    def test_pages_it_points_to_exist(self):
        text = SKILL.read_text("utf-8")
        pages = set(re.findall(r"docs/[\w/-]+\.md", text))
        self.assertGreater(len(pages), 10)
        for page in pages:
            self.assertTrue((REPOSITORY / page).is_file(), page)

    def test_links_between_pages_that_are_shipped(self):
        project = (REPOSITORY / "pyproject.toml").read_text("utf-8")
        listed = re.findall(r'^"(docs/[^"]+)" = "backroom/\.agents', project, re.M)
        shipped = set()
        for name in listed:
            path = REPOSITORY / name
            shipped.update(path.rglob("*.md") if path.is_dir() else [path])
        for page in shipped:
            for link in re.findall(r"\]\(([^)#:]+\.md)", page.read_text("utf-8")):
                target = (page.parent / link).resolve()
                self.assertIn(target, shipped, f"{page.name}: {link}")
