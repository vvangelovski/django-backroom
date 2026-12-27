"""What the browser tests of both example projects share."""

import os
import threading
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.handlers.wsgi import WSGIHandler
from django.test import override_settings, tag

# All browsers say so when drawing a chart changes the size of the box it's in, and carry
# on. Only WebKit's Playwright passes it on as an error.
CHART_DRAWN = "ResizeObserver loop completed with undelivered notifications."
# What each browser says when a request gets no answer.
NO_ANSWER = {
    "Failed to fetch",
    "NetworkError when attempting to fetch resource.",
    "TypeError: Load failed",
}
# With real keys and the real clipboard, but without asking for a permission that only
# Chromium knows.
COPY = """([kind, text]) => {
  const box = document.createElement("textarea");
  box.value = "something to copy";
  box.addEventListener("copy", (event) => {
    event.clipboardData.setData(kind, text);
    event.preventDefault();
  });
  document.body.append(box);
  box.select();
  window.copyFrom = box;
}"""
ENGINES = ("chromium", "firefox", "webkit")


def browser_options():
    """
    The browser that ``E2E_BROWSER`` asks for, and what to start it with. A name that
    isn't one of these is a mistake: another browser would hide it.
    """
    engine = os.environ.get("E2E_BROWSER", "chromium")
    if engine not in ENGINES:
        raise ValueError(
            f"E2E_BROWSER must be chromium, firefox or webkit, not {engine!r}."
        )
    options = {}
    if engine == "chromium" and os.environ.get("E2E_CHROMIUM"):
        options["executable_path"] = os.environ["E2E_CHROMIUM"]
    return engine, options


@tag("e2e")
class BrowserTestCase(StaticLiveServerTestCase):
    # Pages ask what's new, and say so when they're closed. That may arrive while the
    # database is being emptied for the next test, so only a few tests have it on.
    is_live = False

    @classmethod
    def setUpClass(cls):
        engine, options = browser_options()
        # Imported here so the other tests don't need Playwright installed.
        from playwright.sync_api import expect, sync_playwright

        # Playwright's sync API runs an event loop, which Django mistakes for
        # async code touching the database.
        previous = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

        def restore():
            if previous is None:
                del os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"]
            else:
                os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = previous

        cls.addClassCleanup(restore)
        super().setUpClass()
        cls.expect = staticmethod(expect)
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = getattr(playwright, engine).launch(**options)
        cls.addClassCleanup(cls.browser.close)

    def __str__(self):
        """What a failure is called: the same test can fail in one browser only."""
        return f"{super().__str__()} [{browser_options()[0]}]"

    def setUp(self):
        self.lock = self.answer_one_at_a_time()
        if not self.is_live:
            own = {**getattr(settings, "BACKROOM", {}), "LIVE": False}
            changed = override_settings(BACKROOM=own)
            changed.enable()
            self.addCleanup(changed.disable)
        get_user_model().objects.create_superuser("root", password="pw")
        context = self.new_context()
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.problems = []
        self.page.on("pageerror", self.note_error)
        self.page.on("request", self.check_request)
        self.prepare(context)
        self.page.goto("/admin/")
        self.page.get_by_label("Username").fill("root")
        self.page.get_by_label("Password").fill("pw")
        self.page.get_by_role("button", name="Log in").click()
        self.expect(self.page).to_have_url(f"{self.live_server_url}/admin/")
        # Leaving a page that's still loading makes Firefox drop a script and run the ones
        # after it, which then report what's missing. On a page that stays, it doesn't.
        self.page.wait_for_load_state()

    def note_error(self, error):
        if str(error) != CHART_DRAWN:
            self.problems.append(str(error))

    def forget_no_answer(self):
        """A lost connection is reported as an error too, and that's fine for once."""
        self.assertLessEqual(set(self.problems), NO_ANSWER)
        self.problems.clear()

    def click_at_rest(self, link):
        """
        For what's below pictures in a list. Each one that arrives moves the page a little,
        also between pressing the mouse and letting go.
        """
        link.scroll_into_view_if_needed()
        self.page.wait_for_function(
            "() => [...document.querySelectorAll('#list img')].every((i) => i.complete)"
        )
        link.click()

    def copy(self, text, kind="text/plain"):
        """Puts it on the clipboard, for ``ControlOrMeta+v``. Moves the focus."""
        self.page.evaluate(COPY, [kind, text])
        self.page.keyboard.press("ControlOrMeta+c")
        self.page.evaluate("window.copyFrom.remove()")

    def answer_one_at_a_time(self):
        """
        All requests share one connection to SQLite, which can't do several things at once.
        A page asks for several, and an earlier one may still be busy with a look-up. Hold
        the lock to write to the database meanwhile.
        """
        lock = threading.RLock()
        answer = WSGIHandler.get_response

        def one_at_a_time(handler, request):
            with lock:
                return answer(handler, request)

        patch = mock.patch.object(WSGIHandler, "get_response", one_at_a_time)
        patch.start()
        self.addCleanup(patch.stop)
        return lock

    def new_context(self):
        return self.browser.new_context(base_url=self.live_server_url)

    def prepare(self, context):
        """Called before the first page is opened."""

    def tearDown(self):
        self.assertEqual(self.problems, [])

    def check_request(self, request):
        if "/static/admin/" in request.url or "jquery" in request.url.lower():
            self.problems.append(f"Loaded {request.url}")

    def heading(self, name):
        return self.page.get_by_role("heading", level=1, name=name)
