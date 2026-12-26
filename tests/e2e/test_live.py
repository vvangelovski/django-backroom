"""Two people at once, in two browsers. The server's side is in tests/test_live.py."""

import re
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import override_settings
from shop.models import Category, Customer, Order, Product

from backroom import live, progress

from .. import records_who
from .browser import BrowserTestCase


class TwoPeople(BrowserTestCase):
    """``self.page`` is one person's, and ``self.theirs`` is Ana's."""

    is_live = True

    def setUp(self):
        self.lock = self.answer_one_at_a_time()
        patch = mock.patch.object(live, "POLL", 1)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()
        # Someone whose own page only gets here through the database.
        self.ana = User.objects.create_superuser("ana", password="pw")
        context = self.new_context()
        self.addCleanup(context.close)
        self.theirs = context.new_page()
        self.theirs.goto("/admin/")
        self.theirs.get_by_label("Username").fill("ana")
        self.theirs.get_by_label("Password").fill("pw")
        self.theirs.get_by_role("button", name="Log in").click()
        self.expect(self.theirs).to_have_url(f"{self.live_server_url}/admin/")
        # Its questions would lock the table that a test is about to write to.
        self.theirs.goto("about:blank")

    def tearDown(self):
        for page in (self.page, self.theirs):
            page.goto("about:blank")
        self.page.wait_for_timeout(500)
        super().tearDown()

    def look(self):
        """The first question about a list comes after ten seconds."""
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


class LiveTests(TwoPeople):
    @records_who
    def test_form(self):
        category = Category.objects.create(name="Drinks", slug="drinks")
        product = Product.objects.create(name="Tea", category=category, unit_price=1)
        address = f"/admin/shop/product/{product.pk}/change/"
        self.page.goto(address)
        news = self.page.locator("#object-news")
        self.expect(news).to_be_empty()
        name = self.page.get_by_label("Name", exact=True)
        name.fill("Green tea")
        name.press("Home")
        top = name.bounding_box()["y"]

        self.theirs.goto(address)
        self.expect(news).to_contain_text("ana has this open")
        self.expect(self.theirs.locator("#object-news")).to_contain_text(
            "root is editing this"
        )
        self.theirs.get_by_label("Name", exact=True).fill("Black tea")
        self.expect(news).to_contain_text("ana is editing this")
        self.theirs.get_by_role("button", name="Save", exact=True).click()
        self.expect(news).to_contain_text("ana changed this")
        self.expect(news).not_to_contain_text("editing")

        # The cursor is where it was, in the same place on the screen.
        self.page.keyboard.type("Very ")
        self.expect(name).to_have_value("Very Green tea")
        self.assertEqual(name.bounding_box()["y"], top)

    def test_list(self):
        customer = Customer.objects.create(company="A & B")
        first, second, third = (
            Order.objects.create(customer=customer) for _ in range(3)
        )
        self.page.goto("/admin/shop/order/?status__exact=open")
        row = self.page.locator(f"#row-{second.pk}")
        row.get_by_role("checkbox").check()
        top = row.bounding_box()["y"]
        with self.lock:
            Customer.objects.update(company="Corner shop")
            Order.objects.filter(pk=first.pk).update(status="shipped")
            third.delete()
            Order.objects.create(customer=customer)
        self.look()

        offer = self.page.locator("#list-news a")
        self.expect(offer).to_contain_text(re.compile("1 new.*2 gone"))
        self.expect(row).to_contain_text("Corner shop")
        self.expect(row.get_by_role("checkbox")).to_be_checked()
        self.assertEqual(row.bounding_box()["y"], top)
        self.expect(self.page.locator("tbody tr")).to_have_count(3)
        self.expect(self.page.locator("tr[data-gone]")).to_have_count(2)

        offer.click()
        self.expect(self.page.locator("tbody tr")).to_have_count(2)
        self.expect(offer).to_have_count(0)

    def test_an_open_row(self):
        order = Order.objects.create(customer=Customer.objects.create(company="A"))
        tea = Product.objects.create(
            name="Tea",
            category=Category.objects.create(name="Drinks", slug="drinks"),
            unit_price=1,
        )
        line = order.lines.create(product=tea, quantity=3, unit_price=1)
        self.page.goto("/admin/shop/order/")
        self.page.get_by_role("button", name="Details of").click()
        details = self.page.locator(f"#details-body-{order.pk}")
        self.expect(details).to_contain_text("Tea")
        with self.lock:
            Customer.objects.update(company="Corner shop")
            order.lines.filter(pk=line.pk).update(quantity=77)
            Order.objects.update(status="shipped")
        self.look()
        self.expect(details).to_contain_text("77")
        row = self.page.locator(f"#row-{order.pk}")
        self.expect(row.locator(".br-label")).to_have_text("Shipped")
        # It's still open, and closes.
        button = row.get_by_role("button", name="Details of")
        self.expect(button).to_have_attribute("aria-expanded", "true")
        button.click()
        self.expect(details).to_have_count(0)

    def test_a_page_that_just_loaded_does_not_ask(self):
        asked = []
        self.page.on(
            "request", lambda r: asked.append(r) if "/live/" in r.url else None
        )
        self.page.goto("/admin/shop/order/")
        self.page.wait_for_timeout(1500)
        self.assertEqual(asked, [])

    def test_stops_when_logged_out(self):
        self.page.goto("/admin/shop/order/")
        asked = []
        self.page.on(
            "response", lambda r: asked.append(r) if "/live/" in r.url else None
        )
        self.page.context.clear_cookies()
        self.look()
        self.page.wait_for_timeout(3000)
        self.assertEqual([response.status for response in asked], [302])

    def test_carries_on_after_a_long_outage(self):
        Product.objects.create(
            name="Tea",
            category=Category.objects.create(name="Drinks", slug="drinks"),
            unit_price=1,
        )
        self.page.clock.install()
        self.page.goto("/admin/shop/product/")
        asked = []

        def fail(route):
            asked.append(route)
            route.fulfill(status=502)

        self.page.route("**/admin/live/", fail)
        for seconds, count in [(11, 1), (31, 2), (61, 3), (121, 4)]:
            self.page.clock.run_for(seconds * 1000)
            self.page.wait_for_timeout(100)
            self.assertEqual(len(asked), count)
        self.page.unroute("**/admin/live/")
        Product.objects.update(name="Green tea")
        self.page.clock.run_for(241 * 1000)
        self.expect(self.page.get_by_role("link", name="Green tea")).to_be_visible()

    def test_a_page_that_nobody_touches(self):
        for limit, is_asked in [(60, False), (None, True)]:
            asked = []
            with override_settings(BACKROOM={**settings.BACKROOM, "LIVE_IDLE": limit}):
                context = self.new_context()
                self.addCleanup(context.close)
                context.add_cookies(self.page.context.cookies())
                page = context.new_page()
                page.clock.install()
                page.goto("/admin/shop/product/")
                page.clock.run_for(61 * 1000)
                page.wait_for_timeout(300)
                page.on("request", lambda r, asked=asked: asked.append(r.url))
                for _ in range(4):
                    page.clock.run_for(31 * 1000)
                    page.wait_for_timeout(200)
                self.assertEqual(any("/live/" in url for url in asked), is_asked)

    def test_progress(self):
        Product.objects.create(
            name="Tea",
            category=Category.objects.create(name="Drinks", slug="drinks"),
            unit_price=1,
        )
        with mock.patch("shop.work.Thread") as thread:
            self.page.goto("/admin/shop/product/")
            self.page.get_by_role("checkbox").first.check()
            self.page.get_by_label("Action").select_option("check")
            self.page.get_by_role("button", name="Run").click()
            self.expect(self.page.get_by_role("progressbar")).to_be_visible()
        with self.lock:
            job = progress.resume(thread.call_args[1]["args"][0])
            job.say("Tea", total=8)
            job.advance(3)
            job.write()
        self.expect(self.page.get_by_text("3 of 8")).to_be_visible()
        with self.lock:
            job.finish("Two are missing.", url="/admin/")
        self.expect(self.page.get_by_text("Two are missing.")).to_be_visible()
        self.page.get_by_role("button", name="Close").click()
        self.expect(self.page.get_by_text("Two are missing.")).to_have_count(0)
        self.page.wait_for_timeout(300)
        self.page.reload()
        self.expect(self.page.get_by_text("Two are missing.")).to_have_count(0)

    @override_settings(BACKROOM={"HOME": "tests.test_progress.home"})
    def test_home_page(self):
        category = Category.objects.create(name="Drinks", slug="drinks")
        product = Product.objects.create(name="Tea", category=category, unit_price=1)
        self.page.goto("/admin/")
        figure = self.page.locator("#part-0")
        self.expect(figure).to_contain_text("None")
        with self.lock:
            Product.objects.filter(pk=product.pk).update(units_in_stock=42)
        self.look()
        self.expect(figure).to_contain_text("42")
        # Someone is typing in this one.
        self.page.evaluate(
            """() => {
              const box = document.createElement("input");
              document.querySelector("#part-0").append(box);
              box.focus();
            }"""
        )
        self.page.keyboard.type("Hello")
        with self.lock:
            Product.objects.filter(pk=product.pk).update(units_in_stock=43)
        with self.page.expect_response("**/admin/live/"):
            self.look()
        self.page.wait_for_timeout(200)
        self.expect(figure.get_by_role("textbox")).to_have_value("Hello")
