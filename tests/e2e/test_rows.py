"""Rows that open, and a filter for several choices. See also tests/test_rows.py."""

import contextlib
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

    def test_links_beside_a_box_of_the_projects(self):
        """Select2 has a combobox that's no input, and says nothing when it's used."""
        self.page.goto("/admin/shop/product/add/")
        self.page.evaluate(
            """() => {
              const select = document.querySelector("[name=category]");
              select.insertAdjacentHTML("afterend", "<span role=combobox></span>");
              select.value = select.options[1].value;
              select.nextElementSibling.append("Drinks");
            }"""
        )
        link = self.page.get_by_role("link", name="Edit selected category")
        self.expect(link).to_have_attribute(
            "href", re.compile(r"/category/\d+/change/")
        )

    def test_a_link_of_a_package_that_opens_a_list(self):
        from playwright.sync_api import Error

        category = Category.objects.get()
        self.page.goto("/admin/shop/supplier/add/")
        self.page.evaluate(
            """() => document.querySelector("main form").insertAdjacentHTML("beforeend",
              `<input id="id_kind"><a class="related-lookup" id="lookup_id_kind"
                href="/admin/shop/category/">Find one</a>`)"""
        )
        with self.page.expect_popup() as opened:
            self.page.get_by_text("Find one").click()
        # In Firefox the window may be gone before the click is over.
        with opened.value.expect_event("close"), contextlib.suppress(Error):
            opened.value.get_by_role("link", name="Drinks").click()
        self.expect(self.page.locator("#id_kind")).to_have_value(str(category.pk))
        self.expect(self.page).to_have_url(re.compile("/supplier/add/$"))

    def test_the_menu_beside_the_styles_of_a_package(self):
        self.page.goto("/admin/shop/order/")
        self.page.add_style_tag(content=".hidden { display: none !important }")
        menu = self.page.get_by_role("navigation", name="Main")
        self.expect(menu).to_be_visible()
        self.page.set_viewport_size({"width": 390, "height": 800})
        self.expect(menu).to_be_hidden()
        self.page.get_by_role("button", name="Menu").click()
        self.expect(menu).to_be_visible()

    @override_settings(BACKROOM={"ENVIRONMENT": "Staging"})
    def test_which_copy_this_is(self):
        self.page.goto("/admin/shop/order/")
        self.expect(self.page.get_by_text("Staging", exact=True)).to_be_visible()
        self.expect(self.page).to_have_title(re.compile("^Staging: "))
