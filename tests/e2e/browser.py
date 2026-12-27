"""What the browser tests of both example projects share."""

import os
import threading
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.handlers.wsgi import WSGIHandler
from django.test import override_settings, tag


@tag("e2e")
class BrowserTestCase(StaticLiveServerTestCase):
    # Pages ask what's new, and say so when they're closed. That may arrive while the
    # database is being emptied for the next test, so only a few tests have it on.
    is_live = False

    @classmethod
    def setUpClass(cls):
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
        cls.browser = playwright.chromium.launch(
            executable_path=os.environ.get("E2E_CHROMIUM") or None
        )
        cls.addClassCleanup(cls.browser.close)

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
        self.page.on("pageerror", lambda error: self.problems.append(str(error)))
        self.page.on("request", self.check_request)
        self.prepare(context)
        self.page.goto("/admin/")
        self.page.get_by_label("Username").fill("root")
        self.page.get_by_label("Password").fill("pw")
        self.page.get_by_role("button", name="Log in").click()
        self.expect(self.page).to_have_url(f"{self.live_server_url}/admin/")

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
