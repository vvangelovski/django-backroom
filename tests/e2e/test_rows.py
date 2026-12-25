"""Rows that open, and a filter for several choices. See also tests/test_rows.py."""

import json
import re
from unittest import mock

from django.forms import TextInput
from django.test import override_settings
from shop.admin import OrderAdmin
from shop.models import Category, Customer, Order, Product

from backroom.widgets import ArrayInput

from .browser import BrowserTestCase


class RowTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Corner shop")
        tea = Product.objects.create(
            name="Tea",
            category=Category.objects.create(name="Drinks", slug="drinks"),
            unit_price=1,
        )
        for status in ("open", "shipped", "refunded"):
            order = Order.objects.create(customer=customer, status=status)
            order.lines.create(product=tea, quantity=3, unit_price="4.50")

    def test_open_with_the_keyboard(self):
        self.page.goto("/admin/shop/order/")
        button = self.page.get_by_role("button", name="Details of").first
        self.expect(button).to_have_attribute("aria-expanded", "false")
        button.focus()
        self.page.keyboard.press("Enter")
        self.expect(button).to_have_attribute("aria-expanded", "true")
        details = self.page.locator(".br-details")
        self.expect(details.get_by_role("columnheader").first).to_have_text("Product")
        self.expect(details).to_contain_text("4.50")
        # The rows are still ticked and counted as before.
        self.page.locator("thead").get_by_role("checkbox").check()
        self.expect(self.page.get_by_text("3 selected")).to_be_visible()
        button.press("Enter")
        self.expect(details).to_have_count(0)
        # A link in it opens a page, not something inside the row.
        button.press("Enter")
        details.get_by_role("link", name="Tea").click()
        self.expect(self.page).to_have_url(re.compile("/shop/product/"))

    def test_the_arrow_is_in_sight_without_boxes_to_tick(self):
        self.page.set_viewport_size({"width": 390, "height": 800})
        with mock.patch.object(OrderAdmin, "actions", None):
            self.page.goto("/admin/shop/order/")
        self.expect(self.page.get_by_role("checkbox")).to_have_count(0)
        arrow = self.page.get_by_role("button", name="Details of").first
        self.assertGreaterEqual(arrow.bounding_box()["x"], 8)

    def test_on_a_phone(self):
        self.page.set_viewport_size({"width": 390, "height": 800})
        self.page.goto("/admin/shop/order/")
        self.page.get_by_role("button", name="Details of").first.click()
        details = self.page.locator(".br-details")
        self.expect(details).to_contain_text("4.50")
        box = details.bounding_box()
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + box["width"], 390)

    def test_several_choices(self):
        self.page.goto("/admin/shop/order/")
        rows = self.page.locator("tbody tr")
        self.page.locator("summary", has_text="Status").click()
        panel = self.page.get_by_role("group", name=re.compile("Status"))
        panel.get_by_label("Open").check()
        panel.get_by_label("Shipped").check()
        self.page.get_by_role("button", name="Apply").click()
        self.expect(rows).to_have_count(2)
        self.expect(self.page).to_have_url(re.compile("status__in=open%2Cshipped$"))
        self.page.locator("summary", has_text="Status").click()
        self.expect(panel.get_by_label("Shipped")).to_be_checked()
        panel.get_by_label("Open").uncheck()
        panel.get_by_label("Shipped").uncheck()
        self.page.get_by_role("button", name="Apply").click()
        self.expect(rows).to_have_count(3)
        self.expect(self.page).to_have_url(re.compile("/order/$|/order/[?]$"))

    def test_the_name_of_a_choice_ticks_it(self):
        self.page.goto("/admin/shop/order/")
        self.page.locator("summary", has_text="Status").click()
        panel = self.page.get_by_role("group", name=re.compile("Status"))
        panel.get_by_text("Open").click()
        self.expect(panel.get_by_label("Open")).to_be_checked()

    def test_many_items_are_sent_as_one_value(self):
        """The box for an ArrayField, which the shop's database doesn't have."""
        self.page.goto("/admin/shop/category/add/")
        html = ArrayInput(TextInput()).render("codes", ["a, b", "c"], {"id": "codes"})
        self.page.evaluate(
            "html => document.querySelector('main form').insertAdjacentHTML('beforeend', html)",
            html,
        )
        self.page.locator("#codes").click()
        self.page.locator("[name=codes]").last.fill('say "d"')
        sent = self.page.evaluate(
            "() => new FormData(document.querySelector('main form')).getAll('codes')"
        )
        self.assertEqual(
            [json.loads(text) for text in sent], [["a, b", "c", 'say "d"']]
        )

    @override_settings(BACKROOM={"ENVIRONMENT": "Staging"})
    def test_which_copy_this_is(self):
        self.page.goto("/admin/shop/order/")
        self.expect(self.page.get_by_text("Staging", exact=True)).to_be_visible()
        self.expect(self.page).to_have_title(re.compile("^Staging: "))
