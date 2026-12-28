"""
People whose browser, computer and admin don't agree on a language or a time zone. What the
server alone makes of numbers, dates and zones is in tests_roundtrips/.
"""

import datetime
import os

from django.test import override_settings, tag
from django.utils import timezone
from shop.models import Customer, Order, Product

from .browser import browser_options
from .test_accessibility import PHONE, KeyboardTestCase
from .test_typing import PASTE

WIDE = {"width": 1280, "height": 900}
# What someone would have to look for at the side: things that are cut off by the window, but
# for what's in a table or a strip that scrolls by itself.
CUT_OFF = """() => {
  const things = document.querySelectorAll(
    "main :is(a, button, input, select, h1, h2, label), .br-sidebar :is(a, button)",
  );
  const isOut = (element) => {
    if (!element.checkVisibility() || element.closest(".br-table-wrap, .br-dates")) return false;
    const { left, right, width } = element.getBoundingClientRect();
    return width > 1 && (left < -1 || right > innerWidth + 1);
  };
  const found = [...things].filter(isOut).map((element) => element.outerHTML.slice(0, 100));
  if (document.documentElement.scrollWidth > innerWidth) found.push("the page is too wide");
  return found;
}"""


class LocaleTestCase(KeyboardTestCase):
    def use(self, browser=None, **options):
        """Goes on in a browser with other settings, still signed in."""
        context = (browser or self.browser).new_context(
            base_url=self.live_server_url,
            storage_state=self.page.context.storage_state(),
            **options,
        )
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.keyboard = self.page.keyboard
        self.page.on("pageerror", self.note_error)

    def start_chromium(self, language, *arguments):
        """Its date boxes go by the language of its own menus, which only starting sets."""
        if self.browser.browser_type.name != "chromium":
            self.skipTest("Only Chromium can be started in another language.")
        _, start = browser_options()
        browser = self.browser.browser_type.launch(
            **start,
            args=arguments,
            env={**os.environ, "LANGUAGE": language},
        )
        self.addCleanup(browser.close)
        return browser

    def open_selling(self, product):
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_role("tab").nth(1).click()

    def save(self, name="_save"):
        """By its name in the form, which is the same in every language."""
        self.page.locator(f"button[name={name}]").click()

    def saved(self):
        self.expect(self.page.locator(".br-message-success")).to_be_visible()


class DateOrderTests(LocaleTestCase):
    """5/6 is a day in May or in June. The date that they saw in the box is the one saved."""

    @tag("browsers")
    def test_the_box_knows_best(self):
        for locale in ["en-US", "en-GB", "de-DE"]:
            for ends in ["leaving it", "Enter"]:
                with self.subTest(locale=locale, ends=ends):
                    self.use(locale=locale)
                    order = self.open_order()
                    box = self.box("required")
                    box.focus()
                    self.keyboard.type("5/6/2099")
                    seen = box.input_value()
                    self.assertIn(seen, ["2099-05-06", "2099-06-05"])
                    if ends == "Enter":
                        self.keyboard.press("Enter")
                    else:
                        self.box("ordered").focus()
                        self.expect(box).to_have_value(seen)
                        self.button("Save").click()
                    self.saved()
                    order.refresh_from_db()
                    self.assertEqual(order.required.isoformat(), seen)

    def test_without_zeros(self):
        """Chromium misreads some of them. What's meant follows from what it made of it."""
        # The language of the menus, and the one that pages are asked for in.
        for menus, pages in [("en_GB", "en-US"), ("en_US", "de"), ("de", "en-US")]:
            browser = self.start_chromium(menus, f"--accept-lang={pages}")
            self.use(browser)
            self.check_without_zeros(menus, pages)
            # As on Windows and macOS, where a script only learns the language, and the boxes
            # go by the region in the settings of the system.
            self.use(browser, locale=pages)
            self.check_without_zeros(menus, pages)

    def check_without_zeros(self, menus, pages):
        for first, second in [(1, 5), (2, 3), (3, 2), (1, 12), (5, 6), (10, 1)]:
            with self.subTest(menus=menus, pages=pages, typed=f"{first}/{second}"):
                month, day = (first, second) if menus == "en_US" else (second, first)
                self.open_order()  # It remembers what it learned until the next page.
                self.assertEqual(self.page.evaluate("navigator.language"), pages)
                box = self.box("required")
                box.fill("")
                box.focus()
                self.keyboard.type(f"{first}/{second}/2099")
                self.box("ordered").focus()
                meant = datetime.date(2099, month, day).isoformat()
                self.expect(box).to_have_value(meant, timeout=1000)


@tag("browsers")
class DayTests(LocaleTestCase):
    def test_a_day_that_only_leap_years_have(self):
        for ends in ["the button", "Enter"]:
            for how, text in [("typed", "2/29/2028"), ("pasted", "29.02.2028")]:
                with self.subTest(ends=ends, how=how):
                    order = self.open_order()
                    Order.objects.filter(pk=order.pk).update(required=None)
                    self.page.reload()
                    self.enter(how, text, ends)
                    self.saved()
                    order.refresh_from_db()
                    self.assertEqual(order.required, datetime.date(2028, 2, 29))

    def enter(self, how, text, ends):
        box = self.box("required")
        box.focus()
        if how == "typed":
            self.keyboard.type(text)
        else:
            box.evaluate(PASTE, ["text", text])
        if ends == "Enter":
            self.keyboard.press("Enter")
        else:
            self.save()

    def test_a_day_that_there_is_not(self):
        for ends in ["the button", "Enter"]:
            with self.subTest(ends=ends):
                order = self.open_order()
                before = order.required
                self.enter("typed", "2/29/2027", ends)
                box = self.box("required")
                self.expect(box).to_be_focused()
                self.assertTrue(box.evaluate("(box) => box.validity.badInput"))
                self.assertNotEqual(box.evaluate("(box) => box.validationMessage"), "")
                order.refresh_from_db()
                self.assertEqual(order.required, before)
        order = self.open_order()
        self.enter("pasted", "29.02.2027", "the button")
        # It said so, and kept the day from before.
        self.saved()
        order.refresh_from_db()
        self.assertEqual(order.required, before)


@tag("browsers")
class ZoneTests(LocaleTestCase):
    """The browser's own zone has no say in what's stored. The server's has."""

    def enter(self, day, time):
        self.box("offer_ends_0").fill(day)
        self.box("offer_ends_1").fill(time)
        self.save("_continue")

    def shown(self):
        return [self.box(f"offer_ends_{part}").input_value() for part in (0, 1)]

    def test_a_browser_somewhere_else(self):
        product = Product.objects.get(name="Ajvar")
        for language, zone, options, cases in [
            (
                "de",
                "Europe/Skopje",
                {"locale": "en-US", "timezone_id": "America/Los_Angeles"},
                # In the first, only the browser's clock skips this hour.
                {
                    ("2025-03-09", "02:30:00"): "2025-03-09T01:30:00+00:00",
                    ("2025-03-30", "03:00:00"): "2025-03-30T01:00:00+00:00",
                    ("2025-10-26", "03:00:00"): "2025-10-26T02:00:00+00:00",
                    ("2025-03-30", "02:30:00"): None,
                    ("2025-10-26", "02:30:00"): None,
                },
            ),
            (
                "en",
                "UTC",
                {"locale": "de-DE", "timezone_id": "Europe/Skopje"},
                {
                    ("2025-03-30", "02:30:00"): "2025-03-30T02:30:00+00:00",
                    ("2025-10-26", "02:30:00"): "2025-10-26T02:30:00+00:00",
                },
            ),
        ]:
            before = datetime.datetime(2025, 1, 1, tzinfo=datetime.timezone.utc)
            with override_settings(LANGUAGE_CODE=language, TIME_ZONE=zone):
                self.use(**options)
                for typed, moment in cases.items():
                    with self.subTest(zone=zone, typed=typed):
                        with self.lock:
                            Product.objects.filter(pk=product.pk).update(
                                offer_ends=before
                            )
                        self.open_selling(product)
                        self.enter(*typed)
                        if moment:
                            self.saved()
                        else:
                            error = self.page.locator("#id_offer_ends_error")
                            self.expect(error).to_contain_text(" ".join(typed))
                        self.assertEqual(self.shown(), list(typed))
                        with self.lock:
                            product.refresh_from_db()
                        stored = product.offer_ends.astimezone(datetime.timezone.utc)
                        self.assertEqual(
                            stored.isoformat(), moment or before.isoformat()
                        )

    def test_now_is_the_servers(self):
        product = Product.objects.get(name="Ajvar")
        self.use(timezone_id="America/Los_Angeles")
        # New Year has come in Skopje, and is hours away in Los Angeles.
        now = datetime.datetime(2025, 12, 31, 23, 30, 15, tzinfo=datetime.timezone.utc)
        self.page.clock.set_fixed_time(now)
        self.open_selling(product)
        ends = self.page.locator("[data-field=offer_ends]")
        ends.get_by_role("button", name="Today").click()
        ends.get_by_role("button", name="Now").click()
        # The page only knows how far ahead the server is today, in summer or winter.
        there = now + timezone.localtime().utcoffset()
        self.assertEqual(self.shown(), [f"{there:%Y-%m-%d}", f"{there:%H:%M:%S}"])
        self.expect(ends).to_contain_text("Europe/Skopje")


@tag("browsers")
class ScriptTests(LocaleTestCase):
    """Letters of other scripts, as they were typed."""

    ACCENTS = "Cafe\u0301 Ѓорѓи مقهى"  # The first with a combining accent.

    def test_names_that_look_alike(self):
        names = [
            "Ѓорѓи Лозановски",
            "Ѓорѓи Лозановска",
            "مقهى النور",
            "مقهى النورس",
            "Cafe\u0301 Lumen",
            "Caf\u00e9 Lumen",
        ]
        customers = {name: Customer.objects.create(company=name) for name in names}
        for name in names:
            with self.subTest(name=name):
                order = self.open_order()
                box = self.page.get_by_role("combobox", name="Customer")
                box.fill(name)
                option = self.page.locator("#id_customer_options [role=option]")
                # Not to_have_text(), which takes both kinds of "é" for the same.
                self.expect(option.first).to_be_visible()
                index = option.evaluate_all(
                    "(all, name) => all.findIndex((o) => o.textContent.trim() === name)",
                    name,
                )
                self.assertGreaterEqual(index, 0)
                option.nth(index).click()
                self.save("_continue")
                self.saved()
                order.refresh_from_db()
                self.assertEqual(order.customer, customers[name])
                self.assertEqual(box.input_value(), name)

    def test_a_mistake_and_its_correction(self):
        customer = Customer.objects.first()
        self.page.goto(f"/admin/shop/customer/{customer.pk}/change/")
        self.box("company").fill("")
        self.box("contact").fill(self.ACCENTS)
        self.box("company").evaluate("(box) => (box.form.noValidate = true)")
        self.save()
        self.expect(self.page.locator("#id_company_error")).to_be_visible()
        # The list of problems takes the focus a moment after it's there.
        self.expect(self.page.locator("[data-br-problems-target=link]")).to_be_focused()
        self.assertEqual(self.box("contact").input_value(), self.ACCENTS)
        self.box("company").focus()
        self.keyboard.type(self.ACCENTS)
        self.save()
        self.saved()
        customer.refresh_from_db()
        self.assertEqual([customer.company, customer.contact], [self.ACCENTS] * 2)
        # And in the list, by a part of it.
        self.page.goto("/admin/shop/customer/")
        self.box("q").fill("Ѓорѓи")
        self.keyboard.press("Enter")
        link = self.page.locator("#list tbody a", has_text="Ѓорѓи")
        self.expect(link).to_have_count(1)
        self.assertEqual(link.text_content().strip(), self.ACCENTS)


@tag("browsers")
class RightToLeftTests(LocaleTestCase):
    MIXED = "مقهى Lumen رقم 42"

    def setUp(self):
        super().setUp()
        changed = override_settings(LANGUAGE_CODE="ar")
        changed.enable()
        self.addCleanup(changed.disable)
        self.order = Order.objects.filter(status="open").latest("pk")
        customer = self.order.customer
        customer.company = self.MIXED
        customer.save()

    def test_pages(self):
        page = self.page
        address = f"/admin/shop/order/{self.order.pk}/change/"
        for size in [WIDE, PHONE]:
            page.set_viewport_size(size)
            for part in ["/admin/", "/admin/shop/order/", address]:
                with self.subTest(width=size["width"], part=part):
                    page.goto(part)
                    direction = "getComputedStyle(document.body).direction"
                    self.assertEqual(page.evaluate(direction), "rtl")
                    self.assertEqual(page.evaluate(CUT_OFF), [])
            menu = page.locator(".br-sidebar")
            if size == PHONE:
                page.locator("[data-br-sidebar-target=toggle]").click()
                self.expect(menu).to_be_visible()
                self.assertEqual(page.evaluate(CUT_OFF), [])
            else:  # On the right, where a line starts.
                bounds = menu.bounding_box()
                self.assertEqual(bounds["x"] + bounds["width"], size["width"])

    def test_an_order_by_keyboard(self):
        """Along the line, from right to left, on a wide window and on a phone."""
        page, keyboard = self.page, self.keyboard
        for quantity, size in [(7, WIDE), (8, PHONE)]:
            with self.subTest(width=size["width"]):
                page.set_viewport_size(size)
                self.page.goto(f"/admin/shop/order/{self.order.pk}/change/")
                customer = (
                    self.box("customer").locator("xpath=..").get_by_role("combobox")
                )
                self.expect(customer).to_have_value(self.MIXED)
                self.tab_to(page.locator(".br-handle").first)
                places = []
                for name in ["product", "unit_price", "quantity"]:
                    keyboard.press("Tab")
                    box = page.locator(f"#id_lines-0-{name}")
                    self.expect(box).to_be_focused()
                    self.assert_seen()
                    places.append(box.bounding_box()["x"])
                if size == WIDE:
                    self.assertEqual(places, sorted(places, reverse=True))
                keyboard.type(str(quantity))
                self.tab_to(page.locator("button[name=_continue]"))
                keyboard.press("Enter")
                self.saved()
                with self.lock:
                    line = self.order.lines.order_by("position", "pk")[0]
                self.assertEqual(line.quantity, quantity)

    def test_a_popup(self):
        page = self.page
        for size in [WIDE, PHONE]:
            with self.subTest(width=size["width"]):
                page.set_viewport_size(size)
                page.goto(f"/admin/shop/order/{self.order.pk}/change/")
                opener = page.locator(
                    "[data-field=customer] .br-related-actions a"
                ).first
                opener.focus()
                self.keyboard.press("Enter")
                frame = page.frame_locator("dialog iframe")
                company = frame.locator("[name=company]")
                self.expect(company).to_be_focused()
                inner = company.element_handle().owner_frame()
                self.assertEqual(
                    inner.evaluate("getComputedStyle(document.body).direction"), "rtl"
                )
                self.assertEqual(inner.evaluate(CUT_OFF), [])
                self.assertEqual(page.evaluate(CUT_OFF), [])
                self.keyboard.press("Escape")
                self.expect(opener).to_be_focused()

    def test_arrows_follow_the_line(self):
        self.page.goto(f"/admin/shop/product/{Product.objects.first().pk}/change/")
        tabs = self.page.get_by_role("tab")
        first, second = tabs.nth(0), tabs.nth(1)
        self.assertGreater(first.bounding_box()["x"], second.bounding_box()["x"])
        first.focus()
        self.keyboard.press("ArrowLeft")
        self.expect(second).to_be_focused()
        self.expect(second).to_have_attribute("aria-selected", "true")
        self.keyboard.press("ArrowRight")
        self.expect(first).to_be_focused()
