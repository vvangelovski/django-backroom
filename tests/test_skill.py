import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

import backroom

REPOSITORY = Path(__file__).parent.parent
FOLDER = Path(backroom.__file__).parent / ".agents/skills/django-backroom"
SKILL = FOLDER / "SKILL.md"
JOBS = sorted(FOLDER.glob("jobs/*.md"))
SCRIPT = FOLDER / "scripts/compare_admins.py"
STYLES = (REPOSITORY / "docs/guides/styling.md").read_text("utf-8")


def blocks(text, language):
    # Those in a list are indented.
    found = re.findall(rf"^( *)```{language}\n(.*?)^\1```", text, re.S | re.M)
    return [re.sub(rf"^{indent}", "", code, flags=re.M) for indent, code in found]


class SkillTests(SimpleTestCase):
    def test_files_it_points_to_exist(self):
        for file in [SKILL, *JOBS]:
            text = file.read_text("utf-8")
            for page in re.findall(r"docs/[\w/-]+\.md", text):
                with self.subTest(file=file.name, page=page):
                    self.assertTrue((REPOSITORY / page).is_file())
            for page in re.findall(r"(?:jobs|scripts)/\w+\.\w+", text):
                with self.subTest(file=file.name, page=page):
                    self.assertTrue((FOLDER / page).is_file())

    def test_it_leads_to_each_job_and_stays_short(self):
        text = SKILL.read_text("utf-8")
        self.assertGreater(len(JOBS), 8)
        for job in JOBS:
            self.assertIn(f"`jobs/{job.name}`", text)
        description = re.search(r"^description: (.*)$", text, re.M)[1]
        self.assertLessEqual(len(description), 1024)
        # An agent reads this one each time, and one of the others.
        self.assertLess(len(text.split()), 600)
        for job in JOBS:
            self.assertLess(len(job.read_text("utf-8").split()), 1400, job.name)

    def test_code_in_it_is_python(self):
        for job in JOBS:
            for code in blocks(job.read_text("utf-8"), "python"):
                with self.subTest(job=job.name, code=code[:60]):
                    compile(code, job.name, "exec")

    def test_styles_it_names_are_promised(self):
        for job in JOBS:
            if job.name == "upgrade.md":  # Has a pattern to search with.
                continue
            for name in re.findall(r"(?<![\w-])(?:--)?br-[a-z][\w-]*", job.read_text()):
                with self.subTest(job=job.name, name=name):
                    if re.fullmatch(r"--br-series-\d", name):
                        continue
                    self.assertIn(f"`{name}`", STYLES)

    def test_every_block_is_in_its_table(self):
        guide = (REPOSITORY / "docs/guides/templates.md").read_text("utf-8")
        promised = set(
            re.findall(r"^\| `backroom/(\w+\.html)` \| `(\w+)`", guide, re.M)
        )
        table = (FOLDER / "jobs/templates.md").read_text("utf-8")
        table = table.partition("## Which block")[2].partition("There are no others")[0]
        named = set()
        for row in table.splitlines()[4:]:
            cells = row.split("|")
            if len(cells) > 3:
                templates, names = (re.findall(r"`([\w.]+)`", c) for c in cells[2:4])
                named.update((t, name) for t in templates for name in names)
        promised.discard(("base.html", "content"))  # For whole pages.
        self.assertEqual(named, promised)

    def test_it_knows_the_packages_that_are_tested(self):
        guide = (REPOSITORY / "docs/guides/packages.md").read_text("utf-8")
        table = guide.partition("## Works with")[2].partition("## On an older")[0]
        table = table.partition("### On an older")[0]
        packages = re.findall(r"^\| \[([^\]]+)\]", table, re.M)
        self.assertGreater(len(packages), 25)
        text = (FOLDER / "jobs/packages.md").read_text("utf-8")
        listed = text.partition("## Listed there")[2].partition("## Not listed")[0]
        own = {
            "Django REST framework": "REST framework's tokens",
            "djangorestframework-api-key": "API keys",
        }
        for name in packages:
            short = own.get(name, name.replace("django-", "", 1))
            self.assertRegex(listed, rf"(?<![\w-]){short}(?![\w-])", name)

    def test_patterns_have_their_heading_in_the_guide(self):
        guide = (REPOSITORY / "docs/guides/turbo.md").read_text("utf-8")
        text = (FOLDER / "jobs/turbo.md").read_text("utf-8")
        table = text.partition("| Heading |")[2].partition("## 3.")[0]
        headings = [row.split("|")[2].strip() for row in table.splitlines()[2:] if row]
        self.assertEqual(len(headings), 10)
        for heading in headings:
            self.assertRegex(guide, rf"(?m)^##+ {heading}$")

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


class CompareTests(SimpleTestCase):
    """scripts/compare_admins.py, run as a person would, on the example shop."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        path = Path(cls.folder.name)
        (path / "copy_settings.py").write_text(
            "from config.settings import *\n"
            f"DATABASES = {{'default': {{'ENGINE': 'django.db.backends.sqlite3',"
            f" 'NAME': {str(path / 'db.sqlite3')!r}}}}}\n"
        )
        (path / "faulty_settings.py").write_text(
            "from copy_settings import *\nROOT_URLCONF = 'faulty_urls'\n"
        )
        # A list that hides a row, but only from Backroom's page.
        (path / "faulty_urls.py").write_text(
            "from config.urls import *\n"
            "from shop.admin import ShipperAdmin\n"
            "def get_queryset(self, request):\n"
            "    rows = super(ShipperAdmin, self).get_queryset(request)\n"
            "    is_ours = type(self) is not ShipperAdmin\n"
            "    return rows.exclude(pk=rows.first().pk) if is_ours else rows\n"
            "ShipperAdmin.get_queryset = get_queryset\n"
        )
        # As django-hosts does it.
        (path / "hosts_settings.py").write_text(
            "from faulty_settings import *\n"
            "MIDDLEWARE = ['hosts_settings.pick', *MIDDLEWARE]\n"
            "def pick(get_response):\n"
            "    def middleware(request):\n"
            "        request.urlconf = 'faulty_urls'\n"
            "        return get_response(request)\n"
            "    return middleware\n"
        )
        cls.run_python("-m", "django", "migrate", "-v0")
        cls.run_python("-m", "django", "seed_shop")
        cls.run_python(
            "-m",
            "django",
            "shell",
            "-c",
            "from django.contrib.auth.models import User;"
            "User.objects.create_superuser('root', '', 'pw')",
        )

    @classmethod
    def run_python(cls, *args, settings="copy_settings", expect=0):
        folders = [cls.folder.name, REPOSITORY / "examples/shop", REPOSITORY / "src"]
        done = subprocess.run(
            [sys.executable, *map(str, args)],
            cwd=cls.folder.name,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(map(str, folders)),
                "DJANGO_SETTINGS_MODULE": settings,
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        assert done.returncode == expect, done.stdout
        return done.stdout

    def test_the_same_and_nothing_stored(self):
        database = Path(self.folder.name) / "db.sqlite3"
        before = database.read_bytes()
        out = self.run_python(SCRIPT, "--save", "shop.Order", "shop.Tag")
        same, total = re.search(r"The same answer: (\d+) of (\d+)", out).groups()
        self.assertEqual(same, total)
        self.assertGreater(int(total), 100)
        self.assertEqual(database.read_bytes(), before)

    def test_middleware_that_picks_the_addresses(self):
        out = self.run_python(
            SCRIPT, "shop.Shipper", settings="hosts_settings", expect=1
        )
        self.assertIn("DIFFERENT for superuser: /django-admin/shop/shipper/", out)

    def test_a_difference(self):
        out = self.run_python(
            SCRIPT, "shop.Shipper", settings="faulty_settings", expect=1
        )
        self.assertIn("DIFFERENT for superuser: /django-admin/shop/shipper/", out)
        self.assertRegex(
            out, r"shipper/ and \d+ more with the same answer, also for .*viewer"
        )
        self.assertRegex(out, r"count: Django (\d+)\n")
