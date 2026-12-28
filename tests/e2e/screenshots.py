"""
Takes the pictures in the documentation. Run with ``tox -e screenshots`` after a change
to how something looks. They're stored in ``docs/_static/screenshots``.

The name of this file keeps it out of the usual test runs.
"""

import re
from io import StringIO
from pathlib import Path
from unittest import mock

from django import forms
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.template import engines
from django.template.response import TemplateResponse
from django.test import override_settings
from django.urls import path
from shop.admin import OrderAdmin, OrderLineInline, ProductAdmin
from shop.models import Order, Product, Shipper, Supplier

from tests.test_forms import patch_admin

from .camera import CameraTestCase
from .test_live import TwoPeople

STYLING = Path(__file__).parents[2] / "docs/guides/styling.md"
PHONE = {"width": 390, "height": 760}


class Screenshots(CameraTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        User.objects.filter(username="root").update(username="ana", first_name="Ana")
        for number, shipper in enumerate(Shipper.objects.order_by("name")):
            shipper.phone = f"+389 2 555 01{number}0"
            shipper.save()

    def field(self, name):
        return self.page.locator(f".field-{name}").first

    def open_product(self, name, tab=None):
        product = Product.objects.get(name=name)
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        if tab:
            self.page.get_by_role("tab", name=tab).click()

    def test_home_and_look(self):
        page = self.page
        page.set_viewport_size({"width": 1120, "height": 860})
        page.goto("/admin/")
        self.shoot("home")
        page.get_by_label("Theme").select_option("dark")
        self.shoot("home-dark")
        page.get_by_label("Theme").select_option("light")
        page.set_viewport_size(PHONE)
        page.goto("/admin/shop/order/")
        self.shoot("phone-list")
        order = Order.objects.filter(status="open").first()
        page.set_viewport_size({"width": 1120, "height": 900})
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        page.mouse.move(700, 400)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(300)
        self.shoot("phone-form")

    def test_coloured_sidebar(self):
        self.page.set_viewport_size({"width": 1280, "height": 700})
        with self.settings(BACKROOM={**settings.BACKROOM, "SIDEBAR_COLOR": "accent"}):
            self.page.goto("/admin/shop/order/")
            self.shoot("sidebar-color")

    def test_before_and_after(self):
        """The same ``OrderAdmin`` in both admins, for the README."""
        page = self.page
        page.set_viewport_size({"width": 1120, "height": 760})
        for name, address in [("django", "/django-admin"), ("backroom", "/admin")]:
            page.goto(f"{address}/shop/order/")
            self.shoot(f"compare-{name}")
            # Only here is it right to load Django's own files.
            self.problems.clear()

    def test_search(self):
        page = self.page
        page.goto("/admin/shop/order/")
        page.keyboard.press("Control+k")
        box = page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()
        box.press_sequentially("smoked", delay=20)
        self.expect(page.get_by_role("option", name="Smoked trout")).to_be_visible()
        self.shoot("search")

    def test_lists(self):
        page = self.page
        page.goto("/admin/shop/product/")
        self.shoot("list")
        page.locator("summary", has_text="Unit price").click()
        self.shoot("list-filter")
        page.keyboard.press("Escape")
        page.goto("/admin/shop/product/")
        for row in (1, 2, 4):
            page.locator("tbody [type=checkbox]").nth(row).check()
        page.locator("select[name=action]").select_option("publish")
        self.shoot("list-actions")
        page.goto("/admin/shop/shipper/")
        self.shoot(
            "list-editable", page.locator("main h1"), page.locator("main form").last
        )

    def test_forms(self):
        page = self.page
        self.open_product("Smoked trout", "Selling")
        self.shoot("form-tabs")
        page.get_by_role("tab", name="Description").click()
        page.locator("trix-editor").scroll_into_view_if_needed()
        page.locator("trix-editor").click()
        page.keyboard.type("Caught in the Vardar and smoked over beech.")
        page.keyboard.press("Enter")
        page.locator("trix-toolbar [title=Bullets]").click()
        page.keyboard.type("Keeps for three weeks")
        for text in ("Serve cold", "Contains fish"):
            page.keyboard.press("Enter")
            page.keyboard.type(text)
        self.shoot("rich-text", self.field("description"))
        self.field("tags").scroll_into_view_if_needed()
        self.shoot("picker", self.field("tags"))

        page.goto("/admin/shop/order/add/")
        page.locator("#id_customer").click()
        page.keyboard.type("la", delay=20)
        self.expect(
            page.get_by_role("option", name="The Corner Larder")
        ).to_be_visible()
        self.shoot(
            "lookup", self.field("customer"), page.locator("[role=listbox]:visible")
        )

    def test_order(self):
        page = self.page
        order = Order.objects.filter(status="shipped").first()
        page.set_viewport_size({"width": 1120, "height": 900})
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        page.mouse.move(700, 400)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(300)
        self.shoot("form")
        page.get_by_label("Refunded", exact=True).check()
        self.shoot("conditional", self.field("status"), self.field("shipper"))
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        inline = page.locator(".br-inline").first
        inline.evaluate("element => element.scrollIntoView()")
        self.shoot("inline", inline)

    def test_actions_and_messages(self):
        page = self.page
        page.goto("/admin/shop/order/?status__exact=open")
        self.shoot("row-actions", page.locator("main"), margin=0)
        page.get_by_role("button", name="Details of").nth(1).click()
        self.expect(page.locator(".br-details")).to_be_visible()
        self.shoot("list-details", page.locator("main"), margin=0)
        with override_settings(BACKROOM={"ENVIRONMENT": "Staging"}):
            page.goto("/admin/shop/order/")
            self.shoot("environment")
        order = Order.objects.filter(status="open").first()
        url = f"/admin/shop/order/{order.pk}/change/"
        page.goto(url)
        # A colleague saves the same order meanwhile.
        line = order.lines.first()
        line.quantity += 5
        line.save()
        page.locator("[name$=-quantity]").first.fill("2")
        page.get_by_role("button", name="Save", exact=True).click()
        message = page.get_by_role("alert").first
        self.expect(message).to_be_visible()
        self.shoot("conflict", page.locator("main a").first, message)
        page.goto("/admin/shop/product/")
        product = Product.objects.get(name="Smoked trout")
        for label, value in {"Unit price": "9.75", "Units in stock": "40"}.items():
            page.goto(f"/admin/shop/product/{product.pk}/change/")
            page.get_by_role("tab", name="Selling").click()
            page.get_by_label(label).fill(value)
            page.get_by_role("button", name="Save and continue").click()
            self.expect(page.get_by_text("changed successfully")).to_be_visible()
        page.get_by_role("link", name="History").click()
        self.shoot("history", page.locator("main a").first, page.locator("main table"))


class LiveScreenshots(TwoPeople, CameraTestCase):
    """What one person sees of what Ana does."""

    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        User.objects.filter(username="root").update(username="ben", first_name="Ben")
        User.objects.filter(username="ana").update(first_name="Ana")

    def test_list(self):
        self.page.goto("/admin/shop/order/")
        rows = self.page.locator("tbody tr")
        order = Order.objects.filter(status="open").order_by("-ordered")[1]
        with self.lock:
            Order.objects.filter(pk=order.pk).update(status="shipped")
            Order.objects.create(customer=order.customer)
        self.look()
        news = self.page.locator("#list-news")
        self.expect(news).to_contain_text("1 new")
        self.expect(self.page.locator(f"#row-{order.pk}")).to_contain_text("Shipped")
        self.shoot("live-list", self.page.locator("main h1"), rows.nth(3), news)


class LaterScreenshots(CameraTestCase):
    def test_folded(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        patch_admin(self, OrderLineInline, lazy=True, classes=["collapse"])
        patch_admin(self, OrderAdmin, inlines=[OrderLineInline])
        page = self.page
        order = Order.objects.annotate(size=Count("lines")).order_by("-size").first()
        page.set_viewport_size({"width": 1120, "height": 900})
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        page.mouse.move(700, 400)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(300)
        self.shoot(
            "inline-later",
            page.locator(".field-ordered"),
            page.locator(".br-form-buttons"),
        )


class PictureScreenshots(CameraTestCase):
    def test_gallery(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        page = self.page
        page.set_viewport_size({"width": 1120, "height": 1300})
        supplier = Supplier.objects.get(name="Vardar Foods")
        page.goto(f"/admin/shop/supplier/{supplier.pk}/change/")
        gallery = page.locator(".br-gallery")
        page.mouse.move(700, 400)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(300)
        self.shoot("gallery", gallery)
        page.set_viewport_size({"width": 1120, "height": 760})
        page.locator(".br-tile").first.get_by_role("button", name="Edit").click()
        page.get_by_role("button", name="Banner").click()
        page.wait_for_timeout(300)
        self.shoot("picture-editor")


class FormScreenshots(CameraTestCase):
    """The form in the guide to pages of your own, with the code that the guide has."""

    def test_form(self):
        guide = (STYLING.parent / "templates-and-scripts.md").read_text()
        form = guide[guide.index("### Forms") :]
        template = re.search(r"^```html\+django\n(.*?)^```", form, re.S | re.M)[1]
        code = re.search(r"^```python\n(.*?)^```", form, re.S | re.M)[1]
        names = {
            "forms": forms,
            "HttpResponseRedirect": HttpResponseRedirect,
            "TemplateResponse": lambda request, name, *args, **kwargs: TemplateResponse(
                request, engines["django"].from_string(template), *args, **kwargs
            ),
        }
        exec(code, names)

        addresses = OrderAdmin.get_urls

        def get_urls(model_admin):
            view = model_admin.admin_site.admin_view(
                lambda request, pk: names["packing_list"](model_admin, request, pk)
            )
            return [path("<int:pk>/packing/", view), *addresses(model_admin)]

        patch_admin(self, OrderAdmin, get_urls=get_urls)
        page = self.page
        page.goto("/admin/shop/order/1/packing/")
        page.get_by_label("Boxes").fill("0")
        page.get_by_role("button", name="Today").click()
        page.locator("form[method=post]").last.evaluate(
            "form => form.noValidate = true"
        )
        page.get_by_role("button", name="Send").click()
        self.expect(page.locator(".errorlist")).to_be_visible()
        self.shoot(
            "own-form", page.locator("main h1"), page.get_by_role("button", name="Send")
        )


class StyleScreenshots(CameraTestCase):
    """The examples in the guide to styling, with the CSS that the guide has."""

    def show(self, heading, address):
        css = re.search(
            rf"^### {heading}$.*?^```css\n(.*?)^```", STYLING.read_text(), re.S | re.M
        )[1]
        self.page.goto(address)
        self.page.add_style_tag(content=css)

    def test_examples(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        for name, heading in [
            ("theme", "A theme"),
            ("sidebar", "A dark sidebar"),
            ("header", "A strip behind the title"),
            ("dense", "A denser list"),
        ]:
            # Wide enough that no name needs a second line.
            self.page.set_viewport_size({"width": 1280, "height": 700})
            self.show(heading, "/admin/shop/order/")
            self.shoot(f"style-{name}")
        labels = {"status": {"draft": "warning", "published": "success"}}
        with mock.patch.object(ProductAdmin, "status_labels", labels):
            self.show("Rows that need attention", "/admin/shop/product/")
        self.shoot("style-rows")
        product = Product.objects.get(name="Smoked trout")
        address = f"/admin/shop/product/{product.pk}/change/"
        self.show("One field that stands out", address)
        self.page.get_by_role("tab", name="Selling").click()
        self.shoot("style-field", self.page.get_by_role("tabpanel"))
