"""
Installs the wheel of this checkout as anyone would, in an environment that has nothing else,
and works with it. See docs/project/contributing.md.

    python tests_upgrade/clean_install.py [--django 5.2.*] [--python python3.10] [--keep]

Without --django, the installer chooses what Backroom asks for. The project is the one of
going_back.py, outside the repository. The browser is started by the Python that runs this,
if that one has Playwright, and only knows the project's address.

Then it adds what's optional, one by one: pictures without Pillow and with it, and instant
updates without the package redis, without a server for it, and with both.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urljoin

from going_back import REPOSITORY, SEED, Person, Project, check, new_book

from tests.round_trips import filled_in, with_changes

TEMPLATES = ["backroom/base.html", "backroom/form.html", "backroom/widgets/now.html"]
FILES = [
    f"backroom/{name}"
    for name in [
        "app.js",
        "forms.js",
        "app.css",
        "vendor/turbo.js",
        "fonts/golos-text-latin-wght-normal.woff2",
    ]
]
ORIGIN = f"""
import json, sys
import django
django.setup()
import backroom
from django.contrib.staticfiles import finders
from django.template.loader import get_template
print(json.dumps([
    backroom.__file__,
    *[get_template(name).origin.name for name in {TEMPLATES}],
    *[finders.find(name) for name in {FILES}],
]))
"""
IS_THERE = """
import importlib.util, json, sys
print(json.dumps([bool(importlib.util.find_spec(name)) for name in sys.argv[1:]]))
"""
OPTIONAL = ["PIL", "redis", "psycopg", "psycopg2"]
# One black pixel.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b550000000a4944"
    "4154789c636000000002000148afa4710000000049454e44ae426082"
)
COVER = """

class Cover(models.Model):
    book = models.ForeignKey(Book, models.CASCADE)
    picture = models.ImageField(upload_to="covers")
"""
COVER_ADMIN = """

@admin.register(Cover)
class CoverAdmin(admin.ModelAdmin):
    picture_fields = {"picture": {"ratios": ["free", "3:1"]}}
"""
ASGI = """import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_asgi_application()
"""


def free_port():
    with closing(socket.socket()) as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


class Installation(Project):
    def __init__(self, folder, python):
        super().__init__(folder)
        self.python = python
        self.replace(
            "config/settings.py",
            '    "library",\n',
            '    "library",\n    "backroom",\n',
        )
        self.replace(
            "config/urls.py",
            "from django.urls import path\n",
            "from django.urls import path\n\nfrom backroom import site_urls\n",
        )
        self.replace("config/urls.py", "admin.site.urls", "site_urls(admin.site)")
        self.static, self.media = folder / "static", folder / "media"
        self.add(
            "config/settings.py",
            f"STATIC_ROOT, MEDIA_ROOT = {str(self.static)!r}, {str(self.media)!r}\n",
        )

    @property
    def environment(self):
        return {**super().environment, "DJANGO_SETTINGS_MODULE": "config.settings"}

    def add(self, name, text):
        with (self.folder / name).open("a") as file:
            file.write(text)

    def pip(self, *arguments):
        return self.run("-m", "pip", "--disable-pip-version-check", *arguments)

    def versions(self):
        found = json.loads(self.pip("list", "--format", "json"))
        return {package["name"].lower(): package["version"] for package in found}

    def has(self, *names):
        return json.loads(self.run("-c", IS_THERE, *names))

    def fails(self, *arguments):
        """What it says when it fails, or nothing if it doesn't."""
        try:
            self.manage(*arguments)
        except SystemExit as error:
            return str(error)
        return ""

    def warnings(self):
        """What ``manage.py check`` says without failing."""
        done = subprocess.run(
            [self.python, "manage.py", "check"],
            cwd=self.folder,
            env=self.environment,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stderr

    def end_log(self, *expected):
        """What the servers wrote until now, which mustn't have an error in it but these."""
        log = self.log.read_text()
        self.log.write_text("")
        errors = re.findall(r'"\w+ ([^? ]+)\S* HTTP/1.1" (5\d\d)', log)
        check(set(errors) == set(expected), f"  errors of a server: {errors}", log)
        return log

    @contextmanager
    def live(self):
        """The second process, for instant updates."""
        port = free_port()
        command = ["-m", "uvicorn", "config.asgi:application", "--port", str(port)]
        with running([self.python, *command], self) as process:
            wait_for(port, process)
            yield f"http://127.0.0.1:{port}"


@contextmanager
def running(command, project):
    with project.log.open("a") as log:
        process = subprocess.Popen(
            command,
            cwd=project.folder,
            env=project.environment,
            stdout=log,
            stderr=log,
        )
        try:
            yield process
        finally:
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def wait_for(port, process):
    for _ in range(100):
        with closing(socket.socket()) as attempt:
            if attempt.connect_ex(("127.0.0.1", port)) == 0:
                return
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise SystemExit(f"{process.args} doesn't answer")


def is_inside(environment, path):
    return "site-packages" in path and path.startswith(str(environment))


def install(folder, options):
    print("The wheel")
    pip = [sys.executable, "-m", "pip", "-q", "--disable-pip-version-check"]
    subprocess.run(
        [*pip, "wheel", "--no-deps", "-w", folder / "wheel", REPOSITORY], check=True
    )
    (wheel,) = (folder / "wheel").glob("django_backroom-*.whl")
    print(f"  {wheel.name}, SHA-256 {hashlib.sha256(wheel.read_bytes()).hexdigest()}")
    subprocess.run([options.python, "-m", "venv", folder / "environment"], check=True)
    project = Installation(folder, str(folder / "environment/bin/python"))
    chosen = [f"Django=={options.django}"] if options.django else []
    project.pip("install", "-q", str(wheel), *chosen)
    print(f"  {project.run('-V').strip()}: {project.versions()}")
    said = project.pip("check").strip()
    check(said == "No broken requirements found.", f"pip check: {said}")
    check(not any(project.has(*OPTIONAL)), f"none of {', '.join(OPTIONAL)}")
    return project


def look_at_files(project, folder):
    print("\nIts files")
    project.manage("check")
    project.manage("migrate", "-v0")
    project.manage("shell", "-c", SEED)
    print(f"  {project.manage('collectstatic', '--noinput').strip().splitlines()[-1]}")
    for path in json.loads(project.run("-c", ORIGIN)):
        check(path and is_inside(folder / "environment", path), str(path))
    for path in project.static.glob("backroom/**/*.css"):
        names = re.findall(r"url\(\s*[\"']?([^\"')]+)", path.read_text())
        files = [name for name in names if not name.startswith(("data:", "#", "http"))]
        gone = [n for n in files if not (path.parent / n.split("?")[0]).is_file()]
        check(not gone, f"{path.name} finds its {len(files)} files", gone)


def work(project):
    print("\nThe ordinary work")
    person = Person(project, "root")
    books = "/admin/library/book/"
    with project.served() as address:
        page = person.go_to(address)
        for source in re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text):
            found = person.open(source)
            check(found.status == 200 and found.content, source, found.status)
        styles = re.search(r'href="(/static/[^"]+\.css[^"]*)"', page.text)[1]
        font = re.search(r"url\([\"']?([^\"')]+\.woff2)", person.open(styles).text)[1]
        font = urljoin(styles, font)
        check(person.open(font).content[:4] == b"wOF2", font)
        person.log_in()

        data = filled_in(person.open(books + "add/"))
        wrong = {**new_book("Bear", 1, ("Ana", 14)), "price": "a lot"}
        before = project.everything()
        page = person.open(books + "add/", with_changes(data, {**wrong, "_save": "1"}))
        check(page.status == 422, "a wrong price comes back", page.status)
        check("Enter a number such as" in page.text, "  with what's wrong", page.text)
        check('value="a lot"' in page.text, "  and what was typed")
        check(project.everything() == before, "  and nothing was stored")
        data = with_changes(filled_in(page), {"price": "12.50", "_save": "1"})
        page = person.open(books + "add/", data)
        check(page.path == books, "corrected, it's saved", page.text)
        key, *book = project.book("Bear")
        expected = ["Blaze Koneski", "12.50", "One line.\r\nÉ, <b> & „more“."]
        check(book[:3] == expected, f"stored: {book}")
        check([loan[1:] for loan in book[3]] == [("Ana", 14)], "  with its loan")
        page = person.open(books + "?q=Bear")
        check("12.50" in page.text and "Koneski" in page.text, "the list shows it")

        query = {"app_label": "library", "model_name": "book", "field_name": "author"}
        asked = person.open(
            f"/admin/autocomplete/?{urlencode({**query, 'term': 'jan'})}"
        )
        found = [result["text"] for result in json.loads(asked.content)["results"]]
        check(found == ["Tove Jansson"], f"looking up 'jan' finds {found}")
        popup = "/admin/library/author/add/?_popup=1"
        data = with_changes(filled_in(person.open(popup)), {"name": "Goce Smilevski"})
        page = person.open(popup, {**data, "_save": "1"})
        check(
            "Goce Smilevski" in page.text, "an author is added in a pop-up", page.text
        )
        ((author,),) = project.rows(
            "SELECT id FROM library_author WHERE name LIKE 'G%'"
        )
        data = with_changes(
            filled_in(person.open(f"{books}{key}/change/")),
            {"author": str(author), "loans-0-days": "21", "_save": "1"},
        )
        check(person.open(f"{books}{key}/change/", data).path == books, "and is chosen")
        _key, name, *_rest, loans = project.book("Bear")
        check((name, loans[0][2]) == ("Goce Smilevski", 21), "stored", (name, loans))
        in_a_browser(project, address)


def in_a_browser(project, address):
    if not importlib.util.find_spec("playwright"):
        print("  SKIP  no Playwright here, so no browser")
        return
    from playwright.sync_api import expect, sync_playwright

    problems = []
    with sync_playwright() as playwright:
        engine = os.environ.get("E2E_BROWSER", "chromium")
        path = os.environ.get("E2E_CHROMIUM") if engine == "chromium" else None
        browser = getattr(playwright, engine).launch(executable_path=path)
        page = browser.new_page(base_url=address)
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on(
            "response",
            lambda r: (
                problems.append(f"{r.status} {r.url}") if r.status >= 400 else None
            ),
        )
        page.goto("/admin/")
        page.get_by_label("Username").fill("root")
        page.get_by_label("Password").fill("pw")
        page.keyboard.press("Enter")
        expect(page).to_have_url(f"{address}/admin/")
        page.wait_for_load_state()
        page.goto("/admin/library/book/add/")
        page.get_by_label("Title").fill("In a browser")
        page.get_by_role("combobox", name="Author").fill("jan")
        page.locator("[role=option]", has_text="Tove Jansson").click()
        page.get_by_label("Price").fill("7.00")
        page.get_by_label("Bought").fill("2026-12-01")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.locator(".br-message-success")).to_be_visible()
        is_loaded = (
            "document.fonts.ready.then(() => document.fonts.check('1em Golos Text'))"
        )
        fonts = page.evaluate(
            "[...document.fonts].map((f) => f.family + ' ' + f.status)"
        )
        check(page.evaluate(is_loaded), "the font is there", fonts)
        version = f"{engine} {browser.version}"
        browser.close()
    check(not problems, f"nothing failed in {version}", problems)
    _key, author, price, *_rest = project.book("In a browser")
    check((author, price) == ("Tove Jansson", "7.00"), f"stored: {author}, {price}")


def send_file(person, path, name, content, **fields):
    """A form with a file, as a browser sends it."""
    data = with_changes(filled_in(person.open(path)), {**fields, "_save": "1"})
    data.pop("picture", None)
    parts = [
        f'--limit\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
        for key, values in data.items()
        for value in ([values] if isinstance(values, str) else values)
    ]
    parts.append(
        '--limit\r\nContent-Disposition: form-data; name="picture"; '
        f'filename="{name}"\r\nContent-Type: image/png\r\n\r\n'
    )
    body = "".join(parts).encode() + content + b"\r\n--limit--\r\n"
    kind = {"Content-Type": "multipart/form-data; boundary=limit"}
    return person.open(path, body, kind)


def pictures(project):
    print("\nPictures")
    project.add("library/models.py", COVER)
    project.replace(
        "library/admin.py",
        "import Author, Book, Letter",
        "import Author, Book, Cover, Letter",
    )
    project.add("library/admin.py", COVER_ADMIN)
    said = project.fails("check")
    check("fields.E210" in said, "without Pillow, Django's check names it", said)
    check("pip install Pillow" in said, "  and says how to get it")
    project.pip("install", "-q", "Pillow")
    print(f"  Pillow {project.versions()['pillow']}")
    project.manage("check")
    project.manage("makemigrations", "library", "-v0")
    project.manage("migrate", "-v0")
    person = Person(project, "root")
    add = "/admin/library/cover/add/"
    with project.served() as address:
        person.go_to(address)
        person.log_in()
        page = send_file(person, add, "a.png", b"no picture", book="1")
        check(page.status == 422, "a file that's no picture comes back", page.status)
        check(not project.rows("SELECT * FROM library_cover"), "  and isn't stored")
        page = send_file(person, add, "a.png", PNG, book="1")
        check(page.path == "/admin/library/cover/", "a picture is saved", page.text)
    ((name,),) = project.rows("SELECT picture FROM library_cover")
    check((project.media / name).read_bytes() == PNG, f"stored as it was: {name}")


def change_price(person, price):
    path = "/admin/library/book/1/change/"
    data = with_changes(filled_in(person.open(path)), {"price": price, "_save": "1"})
    page = person.open(path, data)
    return page.path.split("?")[0] == "/admin/library/book/" and (
        person.project.book("Bear")[2] == price
    )


def instant_updates(project):
    print("\nInstant updates")
    port = free_port()
    live = {"LIVE": "stream", "LIVE_REDIS": f"redis://127.0.0.1:{port}"}
    project.add("config/settings.py", f"BACKROOM = {live}\n")
    (project.folder / "config/asgi.py").write_text(ASGI)
    person = Person(project, "root")

    said = project.warnings()
    check("backroom.W006" in said, "without the package, the check warns", said)
    check("needs the package redis" in said, "  and names it")
    check("is installed, but" not in said, "  as missing")
    with project.served() as address:
        person.go_to(address)
        person.log_in()
        check(change_price(person, "13.01"), "  a book is saved all the same")
    log = project.end_log()
    check("No module named 'redis'" in log, "  and the log says why nobody hears of it")

    project.pip("install", "-q", "redis", "uvicorn")
    versions = project.versions()
    print(f"  redis {versions['redis']}, uvicorn {versions['uvicorn']}")
    check("W006" not in project.warnings(), "with the package, it doesn't warn")
    with project.served() as address, project.live() as live_address:
        person.go_to(address)
        is_saved = change_price(person, "13.02")
        check(is_saved, "without a server for it, a book is saved")
        log = project.log.read_text()
        is_told = "Could not tell open pages" in log and "No module named" not in log
        check(is_told and "Connection refused" in log, "  and the log says so", log)
        stream = listen(person, live_address)
        check(
            stream.status == 503, "  the live process sends pages away", stream.status
        )
    project.end_log(("/admin/live/stream/", "503"))

    server = shutil.which("redis-server")
    if not server:
        print("  BLOCKED  no redis-server here, so nothing ran with one")
        return
    command = [server, "--port", str(port), "--save", "", "--bind", "127.0.0.1"]
    with running(command, project) as process:
        wait_for(port, process)
        with project.served() as address, project.live() as live_address:
            person.go_to(address)
            stream = listen(person, live_address)
            check(stream.status == 200, "with a server, a page listens", stream.status)
            check("ready" in heard(stream), "  it's told when that works")
            check(change_price(person, "13.03"), "  a book is saved")
            check("look" in heard(stream), "  and the page hears of it at once")
            stream.close()
    check("Could not tell" not in project.end_log(), "  and nobody complained")


def listen(person, live_address):
    """Opens the stream that a form names, as its script does."""
    page = person.open("/admin/library/book/1/change/")
    path = re.search(r'data-br-live-stream-value="([^"]+)"', page.text)[1]
    try:
        return person.opener.open(live_address + path, timeout=20)
    except URLError as error:  # Also what isn't 200.
        return error


def heard(stream):
    """The next event. A line that says nothing keeps the connection open."""
    while line := stream.readline().decode():
        if line.startswith("event:"):
            return line
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--django", help="its version, instead of the newest")
    parser.add_argument("--python", default=sys.executable, help="for the project")
    parser.add_argument("--keep", action="store_true", help="keep the files")
    options = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="clean-install-"))
    try:
        project = install(folder, options)
        look_at_files(project, folder)
        work(project)
        pictures(project)
        instant_updates(project)
        print("\nThe wheel works by itself, and says what's missing.")
    finally:
        if options.keep:
            print(f"The files are in {folder}")
        else:
            shutil.rmtree(folder)


if __name__ == "__main__":
    main()
