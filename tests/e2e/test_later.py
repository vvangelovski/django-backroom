"""Inlines with ``lazy = True``, in tabs, folded and further down the page."""

from django.contrib import admin
from shop.admin import CategoryAdmin, OrderAdmin, OrderLineInline
from shop.models import Category, Customer, Order, Product

from tests.test_forms import patch_admin

from .browser import BrowserTestCase


class LaterTests(BrowserTestCase):
    def setUp(self):
        category = Category.objects.create(name="Drinks", slug="drinks")
        self.order = Order.objects.create(
            customer=Customer.objects.create(company="Bistro Lumen")
        )
        for number in range(3):
            self.order.lines.create(
                product=Product.objects.create(
                    name=f"Jar {number}", category=category, unit_price=1
                ),
                unit_price=number + 1,
                position=number + 1,
            )
        self.url = f"/admin/shop/order/{self.order.pk}/change/"
        super().setUp()
        self.asked = []
        self.page.on(
            "request",
            lambda r: self.asked.append(r.url) if "_inline=" in r.url else None,
        )

    def show_in(self, **attributes):
        patch_admin(self, OrderLineInline, lazy=True, **attributes)
        patch_admin(self, OrderAdmin, inlines=[OrderLineInline])
        self.page.goto(self.url)

    def quantities(self):
        with self.lock:
            return list(self.order.lines.values_list("quantity", flat=True))

    def save(self):
        old = self.page.locator("form[data-controller~=br-unsaved]").element_handle()
        self.page.get_by_role("button", name="Save and continue editing").click()
        self.page.wait_for_function("form => !form.isConnected", arg=old)
        self.expect(self.page.locator(".br-message-success")).to_be_visible()

    def test_folded(self):
        self.show_in(classes=["collapse"])
        page = self.page
        summary = page.locator("summary", has_text="Order lines")
        self.expect(summary).to_contain_text("3")
        page.wait_for_timeout(500)
        # Not opened, so this has nothing to do with them.
        page.get_by_label("Required").fill("2099-01-05")
        self.save()
        self.assertEqual(self.quantities(), [1, 1, 1])
        self.assertEqual(self.asked, [])
        summary.click()
        box = page.locator("[name=lines-1-quantity]")
        box.fill("5")
        # Their own tools work: a lookup, another row, and moving one.
        page.get_by_role("button", name="Add order line").click()
        self.expect(page.locator("[name=lines-3-quantity]")).to_be_visible()
        page.locator("[name=lines-3-quantity]").press("Escape")
        page.get_by_role("button", name="Remove").last.click()
        page.locator(".br-handle").first.press("ArrowDown")
        self.save()
        self.assertEqual(self.quantities(), [5, 1, 1])

    def test_typing_elsewhere_survives_a_failure(self):
        self.show_in(classes=["collapse"])
        page = self.page
        page.get_by_label("Required").fill("2099-01-05")
        page.route(
            "**/*_inline=*",
            lambda route: route.fulfill(
                status=500, content_type="text/html", body="Oh"
            ),
        )
        page.locator("summary", has_text="Order lines").click()
        self.expect(page.locator("[data-notice=part]")).to_be_visible()
        again = page.get_by_role("link", name="Show order lines")
        self.expect(again).to_be_visible()
        page.unroute("**/*_inline=*")
        # Logged out in between, in another tab.
        cookies = page.context.cookies()
        page.context.clear_cookies()
        again.click()
        self.expect(page.locator("[data-notice=loggedOut]")).to_be_visible()
        page.context.add_cookies(cookies)
        again.click()
        self.expect(page.locator("[name=lines-1-quantity]")).to_be_visible()
        self.expect(page.get_by_label("Required")).to_have_value("2099-01-05")
        self.save()

    def test_further_down(self):
        self.page.set_viewport_size({"width": 1100, "height": 300})
        self.show_in()
        self.page.wait_for_timeout(500)
        self.assertEqual(self.asked, [])
        self.page.mouse.move(
            550, 150
        )  # In Firefox, the wheel does nothing before that.
        self.page.mouse.wheel(0, 3000)
        self.expect(self.page.locator("[name=lines-1-quantity]")).to_be_visible()
        self.assertEqual(len(self.asked), 1)
        self.expect(
            self.page.locator("form[data-br-unsaved-dirty-value=true]")
        ).to_have_count(0)

    def test_tab(self):
        category = Category.objects.get()

        class Products(admin.TabularInline):
            model = Product
            fields = ["name", "unit_price"]
            extra = 0
            tab = True
            lazy = True

        patch_admin(
            self,
            CategoryAdmin,
            inlines=[Products],
            fieldsets=[("General", {"fields": ["name", "slug"], "classes": ["tab"]})],
            prepopulated_fields={},
        )
        page = self.page
        page.goto(f"/admin/shop/category/{category.pk}/change/")
        page.wait_for_timeout(300)
        self.assertEqual(self.asked, [])
        page.get_by_role("tab", name="Products").click()
        page.locator("[name$='-0-name']").fill("Jam")
        self.save()
        self.expect(page.get_by_role("tab", name="Products")).to_have_attribute(
            "aria-selected", "true"
        )
        self.expect(page.locator("[name$='-0-name']")).to_have_value("Jam")

    def test_tab_waits_for_its_script(self):
        # On a slow connection, the browser may draw the page before it has our scripts.
        page = self.page

        def answer_late(route):
            page.wait_for_timeout(500)
            route.continue_()

        page.route("**/backroom/forms*.js", answer_late)
        self.test_tab()
