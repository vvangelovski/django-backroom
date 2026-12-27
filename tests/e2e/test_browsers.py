"""
Everyday work that has to be the same in every browser: going back and forth in a filtered
list, and small windows. Everything with the tag "browsers" runs in all three, see
docs/project/contributing.md.
"""

import os
from io import StringIO
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.core.management import call_command
from django.test import SimpleTestCase, tag
from shop.models import Order, Product

from .browser import BrowserTestCase, browser_options

# In a cramped window, where the sidebar is folded, and on a phone.
SMALL = {"width": 779, "height": 535}
PHONE = {"width": 390, "height": 844}

# What someone who gets to a box with Tab sees of it: nothing, if the buttons at the bottom
# lie over it.
COVERED = """() => {
  const element = document.activeElement;
  const buttons = document.querySelector(".br-form-buttons");
  // Some browsers also stop at a table that scrolls.
  if (!element.matches("form :is(a, button, input, select, textarea, summary)")) return "";
  const { left, right, top, bottom } = element.getBoundingClientRect();
  const bar = buttons.getBoundingClientRect();
  if (bottom <= bar.top + 1 && top >= 0) return "";
  return `${element.name || element.textContent}: ${top} to ${bottom}, bar at ${bar.top}`;
}"""


class ChoiceTests(SimpleTestCase):
    """Which browser is started. Needs none."""

    def options(self, **variables):
        with mock.patch.dict(os.environ, variables):
            for name in {"E2E_BROWSER", "E2E_CHROMIUM"} - set(variables):
                os.environ.pop(name, None)
            return browser_options()

    def test_choice(self):
        self.assertEqual(self.options(), ("chromium", {}))
        for name in ("chromium", "firefox", "webkit"):
            self.assertEqual(self.options(E2E_BROWSER=name), (name, {}))

    def test_mistake(self):
        for name in ("safari", "Firefox", ""):
            with self.assertRaisesMessage(ValueError, "chromium, firefox or webkit"):
                self.options(E2E_BROWSER=name)

    def test_own_chromium(self):
        own = {"executable_path": "/a/chrome"}
        self.assertEqual(self.options(E2E_CHROMIUM="/a/chrome"), ("chromium", own))
        for name in ("firefox", "webkit"):
            chosen = self.options(E2E_BROWSER=name, E2E_CHROMIUM="/a/chrome")
            self.assertEqual(chosen, (name, {}))


@tag("browsers")
class EveryBrowserTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()

    def test_back_and_forward_save_nothing_again(self):
        self.page.goto("/admin/shop/product/")
        self.page.locator("summary", has_text="Category").click()
        self.page.get_by_role("link", name="Seafood").click()
        rows = self.page.locator("#list tbody tr")
        self.expect(rows).to_have_count(4)
        filtered = self.page.url
        self.assertIn("category", filtered)
        sent = []
        self.page.on(
            "request", lambda r: sent.append(r.url) if r.method == "POST" else None
        )
        self.page.get_by_role("link", name="Smoked trout").click()
        self.expect(self.heading("Smoked trout")).to_be_visible()
        name = self.page.get_by_label("Name", exact=True)
        name.fill("Smoked trout fillet")
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.locator(".br-message-success")).to_be_visible()
        self.expect(self.page).to_have_url(filtered)
        self.expect(rows).to_have_count(4)
        self.assertEqual(len(sent), 1)
        self.page.go_back()
        self.expect(self.heading("Smoked trout fillet")).to_be_visible()
        self.expect(name).to_have_value("Smoked trout fillet")
        self.page.go_forward()
        self.expect(self.page).to_have_url(filtered)
        self.expect(rows).to_have_count(4)
        self.assertEqual(len(sent), 1)
        self.assertEqual(LogEntry.objects.count(), 1)
        self.assertEqual(Product.objects.filter(name="Smoked trout fillet").count(), 1)

    def test_small_windows(self):
        order = Order.objects.filter(status="open").first()
        for size in (SMALL, PHONE):
            with self.subTest(**size):
                self.page.set_viewport_size(size)
                self.page.goto(f"/admin/shop/order/{order.pk}/change/")
                self.check_search(size)
                self.check_fields()
                save = self.page.get_by_role("button", name="Save", exact=True)
                self.expect(save).to_be_in_viewport(ratio=1)
                save.click()
                self.expect(self.page.locator(".br-message-success")).to_be_visible()

    def check_search(self, size):
        """The search opens from the sidebar, and leaves the focus where it was."""
        if size == PHONE:
            self.page.get_by_role("button", name="Menu").click()
        nav = self.page.get_by_role("navigation", name="Main")
        self.expect(nav.get_by_role("link", name="Products")).to_be_visible()
        opener = self.page.locator(".br-sidebar").get_by_role("button", name="Search")
        opener.focus()
        self.page.keyboard.press("Enter")
        box = self.page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()
        self.page.keyboard.type("trout")
        option = self.page.get_by_role("option", name="Smoked trout")
        self.expect(option).to_be_in_viewport(ratio=1)
        self.page.keyboard.press("Escape")
        self.expect(box).to_be_hidden()
        self.expect(opener).to_be_focused()
        if size == PHONE:
            self.page.get_by_role("button", name="Menu").click()

    def check_fields(self):
        """Tab goes through the whole form, and each box is above the buttons."""
        self.page.locator("form [name]:visible").first.focus()
        visited = 0
        for _ in range(150):
            if self.page.evaluate(
                "() => !!document.activeElement.closest('.br-form-buttons')"
            ):
                break
            self.assertEqual(self.page.evaluate(COVERED), "")
            visited += 1
            self.page.keyboard.press("Tab")
        else:
            self.fail("Tab never got to the buttons.")
        self.assertGreater(visited, 10)
