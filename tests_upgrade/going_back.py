"""
Takes a small project from Django's admin to Backroom and back, and removes the package, on
one database that's never reset. See docs/project/contributing.md.

    python tests_upgrade/going_back.py [--django 5.2.*] [--keep]

It builds the wheel from this checkout and makes two environments: one that only has Django,
and one with the wheel. Each part runs in processes of its own, outside the repository. What's
sent and what's checked comes from here, over HTTP, and the database is read without Django.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing, contextmanager
from html import unescape
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

import django
from django.conf import settings

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parent
sys.path.insert(0, str(REPOSITORY))
# Only to read forms with the tools of the other tests. The project has its own processes.
settings.configure(
    INSTALLED_APPS=[
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
    ]
)
django.setup()

from tests.round_trips import filled_in, with_changes  # noqa: E402

TABLES = ["library_author", "library_book", "library_loan", "library_letter"]
SEED = """
from django.contrib.auth.models import Permission, User
from library.models import Author
User.objects.create_superuser("root", "", "pw")
clerk = User.objects.create_user("clerk", "", "pw", is_staff=True)
clerk.user_permissions.set(Permission.objects.filter(
    codename__in=["view_book", "change_book", "view_loan", "change_loan"]))
Author.objects.create(name="Blaze Koneski")
Author.objects.create(name="Tove Jansson")
"""
WHERE = """
import importlib.util, json, sys
import django
spec = importlib.util.find_spec("backroom")
print(json.dumps([django.get_version(), spec and spec.origin, sys.path]))
"""


def check(is_right, text, found=""):
    print(f"  {'ok  ' if is_right else 'FAIL'}  {text}", flush=True)
    if not is_right:
        raise SystemExit(f"Expected something else: {text}\n{found}")


class Project:
    """A copy of the project outside the repository, with its database."""

    def __init__(self, folder):
        self.folder = folder / "project"
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(HERE / "library_project", self.folder, ignore=ignore)
        self.database = folder / "library.sqlite3"
        self.log = folder / "server.log"
        self.original = self.code()
        self.python = None

    def code(self):
        """What each file holds."""
        return {
            str(path.relative_to(self.folder)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in sorted(self.folder.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts
        }

    @property
    def environment(self):
        """Nothing that could lead Python back to the repository."""
        kept = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("PYTHON", "DJANGO", "VIRTUAL_ENV"))
        }
        return {**kept, "REHEARSAL_DATABASE": str(self.database)}

    def run(self, *arguments):
        done = subprocess.run(
            [self.python, *arguments],
            cwd=self.folder,
            env=self.environment,
            capture_output=True,
            text=True,
        )
        if done.returncode:
            raise SystemExit(f"{arguments} failed:\n{done.stdout}{done.stderr}")
        return done.stdout

    def manage(self, *arguments):
        return self.run("manage.py", *arguments)

    def replace(self, name, old, new):
        path = self.folder / name
        text = path.read_text()
        assert text.count(old) == 1, (name, old)
        path.write_text(text.replace(old, new))

    @contextmanager
    def served(self):
        with closing(socket.socket()) as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        with self.log.open("a") as log:
            server = subprocess.Popen(
                [self.python, "manage.py", "runserver", "--noreload", str(port)],
                cwd=self.folder,
                env=self.environment,
                stdout=log,
                stderr=log,
            )
            try:
                yield f"http://127.0.0.1:{port}"
            finally:
                server.terminate()
                server.wait()

    # The database, without Django

    def rows(self, sql, *values):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(sql, values).fetchall()

    def tables(self):
        found = self.rows("SELECT name FROM sqlite_master WHERE type = 'table'")
        return sorted(name for (name,) in found)

    def everything(self):
        return {
            name: sorted(map(repr, self.rows(f'SELECT * FROM "{name}"')))
            for name in self.tables()
        }

    def count_writes(self):
        """The database itself notes each row that's written, even with the same values."""
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("CREATE TABLE rehearsal_writes (what TEXT)")
            for table in [*TABLES, "django_admin_log"]:
                for what in ("INSERT", "UPDATE", "DELETE"):
                    connection.execute(
                        f"CREATE TRIGGER rehearsal_{table}_{what} AFTER {what} ON {table} "
                        f"BEGIN INSERT INTO rehearsal_writes VALUES ('{table} {what}'); END"
                    )
            connection.commit()

    def writes(self):
        return Counter(
            what for (what,) in self.rows("SELECT what FROM rehearsal_writes")
        )

    def book(self, title):
        ((key, author, price, notes),) = self.rows(
            "SELECT b.id, a.name, b.price, b.notes FROM library_book b "
            "JOIN library_author a ON a.id = b.author_id WHERE b.title = ?",
            title,
        )
        loans = self.rows(
            "SELECT id, reader, days FROM library_loan WHERE book_id = ? ORDER BY id",
            key,
        )
        return key, author, f"{price:.2f}", notes, loans


class Person:
    """Someone with a browser that stays open all the time."""

    def __init__(self, project, name):
        self.project, self.name = project, name
        self.opener = build_opener(ProxyHandler({}), HTTPCookieProcessor())
        self.address = None

    def open(self, path, data=None, headers=()):
        """``data`` is what a form sends, or the body itself."""
        url = self.address + path
        if data is not None and not isinstance(data, bytes):
            data = urlencode(data, doseq=True).encode()
        request = Request(url, data, {"Referer": url, **dict(headers)})
        try:
            answer = self.opener.open(request)
        except HTTPError as error:
            answer = error
        content = answer.read()
        return SimpleNamespace(
            status=answer.status,
            path=answer.url[len(self.address) :],
            content=content,
            charset="utf-8",
            text=unescape(content.decode(errors="replace")),
        )

    def go_to(self, address):
        self.address = address
        for _ in range(100):
            try:
                return self.open("/admin/login/")
            except URLError:
                time.sleep(0.1)
        raise SystemExit(f"No server at {address}, see {self.project.log}")

    def log_in(self):
        data = filled_in(self.open("/admin/login/"))
        changes = {"username": self.name, "password": "pw", "next": "/admin/"}
        page = self.open("/admin/login/", with_changes(data, changes))
        check(page.path == "/admin/", f"{self.name} logs in", page.text)

    def is_logged_in(self):
        page = self.open("/admin/")
        check(page.path == "/admin/", f"{self.name} is still logged in", page.path)

    def save(self, path, changes, expected, text):
        """Sends a form once, and compares what the database noted about it."""
        data = filled_in(self.open(path))
        before = self.project.writes()
        page = self.open(path, with_changes(data, {**changes, "_save": "1"}))
        is_saved = (
            page.status == 200 and page.path.split("?")[0] == "/admin/library/book/"
        )
        check(is_saved, text, page.text)
        found = dict(self.project.writes() - before)
        check(found == expected, f"written: {found}", f"instead of {expected}")


def writes(added=0, changed=0, is_new=False):
    """One book, some of its loans, the project's one letter and one line in the log."""
    counts = {
        f"library_book {'INSERT' if is_new else 'UPDATE'}": 1,
        "library_loan INSERT": added,
        "library_loan UPDATE": changed,
        "library_letter INSERT": 1,
        "django_admin_log INSERT": 1,
    }
    return {what: count for what, count in counts.items() if count}


def new_book(title, author, *loans):
    data = {
        "title": title,
        "author": str(author),
        "price": "12.50",
        "bought": "2026-12-01",
        "notes": "One line.\r\nÉ, <b> & „more“.",
        "loans-TOTAL_FORMS": str(len(loans)),
    }
    for row, (reader, days) in enumerate(loans):
        data[f"loans-{row}-reader"], data[f"loans-{row}-days"] = reader, str(days)
    return data


def make_environments(folder, version):
    print("Environments")
    pip = [sys.executable, "-m", "pip", "-q", "--disable-pip-version-check"]
    subprocess.run(
        [*pip, "wheel", "--no-deps", "-w", folder / "wheel", REPOSITORY], check=True
    )
    (wheel,) = (folder / "wheel").glob("django_backroom-*.whl")
    pythons = []
    for name, packages in (("original", []), ("trial", [wheel])):
        subprocess.run([sys.executable, "-m", "venv", folder / name], check=True)
        python = str(folder / name / "bin/python")
        install = [python, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
        subprocess.run([*install, f"Django=={version}", *packages], check=True)
        pythons.append(python)
    print(f"  Python {sys.version.split()[0]}, {wheel.name}")
    return pythons


def rehearse(folder, version):
    original, trial = make_environments(folder, version)
    project = Project(folder)
    boss, clerk = Person(project, "root"), Person(project, "clerk")

    def where_from():
        """Django's version, and where a process of the project's finds Backroom."""
        django_version, origin, places = json.loads(project.run("-c", WHERE))
        leaks = [place for place in places if place.startswith(str(REPOSITORY))]
        check(not leaks, "nothing leads to the repository", leaks)
        return django_version, origin

    def permissions(address):
        """The clerk may change books and loans, and nothing else."""
        clerk.address = address
        for path, status in {
            f"/admin/library/book/{first}/change/": 200,
            "/admin/library/book/add/": 403,
            f"/admin/library/book/{first}/delete/": 403,
            "/admin/library/letter/": 404,  # Not in the admin at all.
            "/admin/library/author/": 403,
            "/admin/auth/user/": 403,
        }.items():
            found = clerk.open(path).status
            check(found == status, f"clerk, {path}: {status}", found)

    print("\n1. Django's admin, as the project always was")
    project.python = original
    django_version, origin = where_from()
    check(origin is None, f"Django {django_version}, without Backroom", origin)
    project.manage("migrate", "-v0")
    project.manage("shell", "-c", SEED)
    project.count_writes()
    with project.served() as address:
        for person in (boss, clerk):
            person.go_to(address)
            person.log_in()
        boss.save(
            "/admin/library/book/add/",
            new_book("Bear", 1, ("Ana", 14), ("Boris", 21)),
            writes(added=2, is_new=True),
            "a book with two loans is added",
        )
        page = boss.open("/admin/library/book/1/change/")
        check("admin/css/base.css" in page.text, "the page is Django's")
        first, _author, _price, notes, loans = project.book("Bear")
        ana, boris = loans
        permissions(address)
        clerk.save(
            f"/admin/library/book/{first}/change/",
            {"price": "13.00"},
            writes(),
            "clerk changes the price",
        )

    print("\n2. Backroom, from the wheel")
    project.python = trial
    django_version, origin = where_from()
    check("site-packages" in (origin or ""), f"Django {django_version}, {origin}")
    project.replace(
        "config/settings.py", '    "library",\n', '    "library",\n    "backroom",\n'
    )
    project.replace(
        "config/urls.py",
        "from django.urls import path\n",
        "from django.urls import path\n\nfrom backroom import site_urls\n",
    )
    project.replace("config/urls.py", "admin.site.urls", "site_urls(admin.site)")
    project.manage("check")
    project.manage("migrate", "-v0")
    with project.served() as address:
        boss.go_to(address)
        boss.is_logged_in()
        page = boss.open(f"/admin/library/book/{first}/change/")
        is_ours = "backroom/" in page.text and "admin/css/base.css" not in page.text
        check(is_ours, "the page is Backroom's")
        boss.save(
            f"/admin/library/book/{first}/change/",
            {
                "notes": "Changed in Backroom.",
                "loans-0-days": "30",
                "loans-TOTAL_FORMS": "3",
                "loans-2-reader": "Vera",
                "loans-2-days": "7",
            },
            writes(added=1, changed=1),
            "the book, one of its loans and a new one are saved",
        )
        boss.save(
            "/admin/library/book/add/",
            new_book("Moominland", 2, ("Goran", 10)),
            writes(added=1, is_new=True),
            "a second book is added",
        )
        permissions(address)
    second, *_rest = project.book("Moominland")
    expected = {
        "Bear": (
            first,
            "Blaze Koneski",
            "13.00",
            "Changed in Backroom.",
            [(ana[0], "Ana", 30), boris, (boris[0] + 1, "Vera", 7)],
        ),
        "Moominland": (
            second,
            "Tove Jansson",
            "12.50",
            notes,
            [(boris[0] + 2, "Goran", 10)],
        ),
    }
    for title, book in expected.items():
        check(
            project.book(title) == book,
            f"{title} is stored: {book}",
            project.book(title),
        )
    state = project.everything()

    print("\n3. The project without Backroom, on the same database")
    project.replace("config/settings.py", '    "backroom",\n', "")
    project.replace("config/urls.py", "site_urls(admin.site)", "admin.site.urls")
    project.replace("config/urls.py", "\nfrom backroom import site_urls\n", "")
    check(project.code() == project.original, "the code is the original again")
    project.python = original
    django_version, origin = where_from()
    check(origin is None, f"Django {django_version}, and there's no Backroom", origin)
    try:
        project.run("-c", "import backroom")
    except SystemExit as error:
        is_gone = re.search(
            "ModuleNotFoundError: No module named 'backroom'", str(error)
        )
        check(is_gone, "import backroom fails", error)
    else:
        check(False, "import backroom fails")
    project.manage("check")
    project.manage("makemigrations", "--check", "--dry-run")
    plan = project.manage("showmigrations", "--plan")
    check("[ ]" not in plan, "check passes, and no migration is missing", plan)
    left = [name for name in project.tables() if name.startswith("backroom_")]
    check(len(left) == 2, f"its tables are still there: {', '.join(left)}", left)
    check(project.everything() == state, "the database is as Backroom left it")
    with project.served() as address:
        boss.go_to(address)
        boss.is_logged_in()
        for title, (key, _author, price, notes, loans) in expected.items():
            page = boss.open(f"/admin/library/book/{key}/change/")
            check("admin/css/base.css" in page.text, f"{title} opens in Django's admin")
            data = filled_in(page)
            shown = [
                (
                    int(data[f"loans-{n}-id"][0]),
                    data[f"loans-{n}-reader"][0],
                    int(data[f"loans-{n}-days"][0]),
                )
                for n in range(int(data["loans-INITIAL_FORMS"][0]))
            ]
            found = data["title"], data["price"], data["notes"], shown
            check(
                found == ([title], [price], [notes], loans), "  with its values", found
            )
        page = boss.open(f"/admin/library/book/{first}/history/")
        lines = re.findall(r"<tr>\s*<th scope=\"row\">.*?</tr>", page.text, re.S)
        check(len(lines) == 3, "its history has all three changes", page.text)
        said = [re.sub(r"<[^>]*>|\s+", " ", line).lower() for line in lines]
        check(
            sum("vera" in line and "notes" in line for line in said) == 1,
            "  and what Backroom wrote there, once",
            said,
        )
        permissions(address)
        clerk.save(
            f"/admin/library/book/{first}/change/",
            {"notes": "Changed after going back.", "loans-2-days": "8"},
            writes(changed=1),
            "clerk changes the book and the loan that was added in Backroom",
        )
        boss.save(
            f"/admin/library/book/{second}/change/",
            {
                "price": "9.90",
                "loans-TOTAL_FORMS": "2",
                "loans-1-reader": "Ilina",
                "loans-1-days": "5",
            },
            writes(added=1),
            "the book that was added in Backroom gets a price and a loan",
        )
        page = boss.open(f"/admin/library/book/{second}/change/")
        data = filled_in(page)
        found = data["price"] + data["loans-1-reader"]
        check(found == ["9.90", "Ilina"], "and the page shows them", found)
    _key, *_same, loans = project.book("Bear")
    check(loans[2] == (boris[0] + 1, "Vera", 8), "the loan has the new value", loans)
    letters = project.rows("SELECT text FROM library_letter ORDER BY id")
    who = [text for (text,) in letters]
    check(len(who) == 6, f"six saves, six letters: {who}", who)
    log = project.log.read_text()
    errors = re.findall(r'^.*HTTP/1.1" 5\d\d.*$', log, re.M)
    check(not errors, "no server had an error", errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--django", default=django.get_version(), help="its version")
    parser.add_argument("--keep", action="store_true", help="keep the files")
    options = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="going-back-"))
    try:
        rehearse(folder, options.django)
        print("\nNothing was lost, and nothing was done twice.")
    finally:
        if options.keep:
            print(f"The files are in {folder}")
        else:
            shutil.rmtree(folder)


if __name__ == "__main__":
    main()
