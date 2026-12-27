"""The examples in docs/guides/turbo.md, which are in examples/shop/desk."""

import re
from io import StringIO
from unittest import mock

from desk.models import Note, PackedLine
from django.contrib.auth.models import User
from django.core.management import call_command
from shop.models import Customer, Order, Product

from .browser import BrowserTestCase


class DeskTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        changed = mock.patch("desk.courier.DELAY", 0.3)
        changed.start()
        self.addCleanup(changed.stop)
        super().setUp()
        self.page.set_default_timeout(8000)
        self.order = Order.objects.filter(status="shipped").first()

    def open_order(self, order=None):
        order = order or self.order
        self.page.goto(f"/admin/desk/deskorder/{order.pk}/change/")

    def test_slow_part_and_a_copy_button(self):
        # The others let any button copy.
        if self.browser.browser_type.name == "chromium":
            self.page.context.grant_permissions(["clipboard-write"])
        self.open_order()
        courier = self.page.locator("#courier")
        self.expect(courier).to_contain_text("On its way to")
        courier.get_by_role("button", name="Copy").click()
        self.expect(courier.get_by_role("button")).to_have_text("Copied")
        self.page.get_by_role("searchbox", name="Find a page").focus()
        self.page.keyboard.press("ControlOrMeta+v")
        self.expect(self.page.locator(":focus")).to_have_value(f"HW-{self.order.pk:06}")

    def test_courier_does_not_answer(self):
        with mock.patch("desk.courier.where_is", side_effect=OSError):
            self.open_order()
            courier = self.page.locator("#courier")
            self.expect(courier).to_contain_text("didn’t answer")
        courier.get_by_role("link", name="Try again").click()
        self.expect(courier).to_contain_text("On its way to")

    def test_part_that_fails(self):
        """The rest of the page stays, with what was typed."""
        with mock.patch("desk.courier.where_is", side_effect=ValueError):
            self.open_order()
            message = self.page.get_by_role("alert")
            self.expect(message).to_contain_text("A part of this page")
        self.expect(self.page.locator("[name=lines-0-quantity]")).to_be_visible()

    def test_part_that_fails_before_our_scripts_are_there(self):
        def answer_late(route):
            self.page.wait_for_timeout(500)
            route.continue_()

        self.page.route("**/backroom/app*.js", answer_late)
        self.test_part_that_fails()

    def test_details_of_what_was_picked(self):
        Customer.objects.create(company="Quayside Cafe", city="Hull", country="UK")
        self.open_order()
        card = self.page.locator("#customer-card")
        self.expect(card).to_contain_text(self.order.customer.city)
        self.page.locator("#id_customer").fill("quay")
        self.page.get_by_role("option", name="Quayside Cafe").click()
        self.expect(card).to_contain_text("Hull, UK")
        self.expect(card).to_contain_text("0 orders so far")
        self.page.goto("/admin/desk/deskorder/add/")
        self.expect(card).to_contain_text("Choose a customer first")

    def test_notes_leave_the_form_alone(self):
        self.open_order()
        self.page.locator("[name=lines-0-quantity]").fill("77")
        notes = self.page.locator("#notes")
        for text in ("Ring twice", "Back door"):
            notes.get_by_label("New note").fill(text)
            self.expect(notes).to_contain_text(f"{200 - len(text)} left")
            notes.get_by_role("button", name="Add note").click()
            self.expect(notes.get_by_role("listitem").last).to_contain_text(text)
        notes.get_by_label("New note").fill("   ")
        notes.get_by_role("button", name="Add note").click()
        self.expect(notes).to_contain_text("This field is required")
        self.expect(self.page.locator("[name=lines-0-quantity]")).to_have_value("77")
        self.assertEqual(Note.objects.count(), 2)

    def test_change_one_value_in_a_list(self):
        self.page.goto("/admin/desk/deskorder/?q=corner")
        address = self.page.url
        cell = self.page.locator("td.field-quick_status").first
        cell.get_by_role("link").click()
        self.expect(cell.get_by_role("combobox")).to_be_focused()
        cell.get_by_role("link", name="Cancel").click()
        cell.get_by_role("link").click()
        cell.get_by_role("combobox").select_option("Cancelled")
        cell.get_by_role("button", name="Save").click()
        self.expect(cell).to_have_text("Cancelled")
        self.assertEqual(self.page.url, address)
        self.assertEqual(Order.objects.filter(status="cancelled").count(), 1)

    def test_quick_look(self):
        self.page.goto("/admin/desk/deskorder/")
        links = self.page.get_by_role("link", name="Peek")
        dialog = self.page.get_by_role("dialog", name="Quick look")
        for number in (0, 0, 1):
            links.nth(number).click()
            self.expect(dialog).to_be_visible()
            name = self.page.locator("th.field-__str__, td.field-__str__").nth(number)
            self.expect(dialog.get_by_role("heading")).to_have_text(name.inner_text())
            dialog.get_by_role("button", name="Close").click()
            self.expect(dialog).to_be_hidden()
        # Also after the list was drawn again.
        self.page.locator("#page-next").click()
        self.expect(self.page).to_have_url(re.compile(r"p=2"))
        links.first.click()
        self.expect(dialog).to_be_visible()

    def test_preview_while_typing(self):
        tea = Product.objects.get(name="Mountain tea")
        Product.objects.filter(pk=tea.pk).update(unit_price=20)
        self.page.goto("/admin/desk/deskorder/")
        self.page.get_by_role("link", name="Raise prices").click()
        percent = self.page.get_by_label("Raise by (%)")
        percent.press_sequentially("10", delay=30)
        row = self.page.get_by_role("row", name="Mountain tea")
        self.expect(row).to_contain_text("22.00")
        self.expect(percent).to_be_focused()
        self.page.get_by_label("Category").select_option("Drinks")
        button = self.page.get_by_role("button", name="Change 4 prices")
        tea.refresh_from_db()
        self.assertEqual(tea.unit_price, 20)
        button.click()
        self.expect(self.page.get_by_text("4 prices changed.")).to_be_visible()
        tea.refresh_from_db()
        self.assertEqual(tea.unit_price, 22)
        percent.fill("500")
        self.expect(self.page.locator("#preview")).to_contain_text("less than or equal")

    def test_one_button_several_updates(self):
        order = Order.objects.filter(status="open").first()
        order.lines.all().delete()
        for name in ("Olives", "Rye loaf"):
            product = Product.objects.get(name=name)
            order.lines.create(product=product, unit_price=1, quantity=2)
        self.open_order(order)
        count = self.page.locator("#packed-count")
        row = self.page.locator("tr[id^=line-]", has_text="Rye loaf")
        start_over = self.page.get_by_role("button", name="Start over")
        self.expect(count).to_have_text("0 of 2 packed")
        for _again in range(2):
            row.get_by_role("button", name="Pack").click()
            self.expect(count).to_have_text("1 of 2 packed")
            self.expect(row.get_by_text("Packed")).to_be_visible()
            self.expect(row.get_by_role("button", name="Take out")).to_be_focused()
            with self.page.expect_event("dialog") as asked:
                start_over.click(no_wait_after=True)
            asked.value.dismiss()
            self.expect(count).to_have_text("1 of 2 packed")
            with self.page.expect_event("dialog") as asked:
                start_over.click(no_wait_after=True)
            asked.value.accept()
            self.expect(count).to_have_text("0 of 2 packed")
        row.get_by_role("button", name="Pack").click()
        row.get_by_role("button", name="Take out").click()
        self.expect(count).to_have_text("0 of 2 packed")
        self.assertFalse(PackedLine.objects.exists())

    def test_board(self):
        self.page.goto("/admin/desk/deskorder/board/")
        columns = {
            name: self.page.locator(f"section[data-status={name}]")
            for name in ("open", "shipped", "cancelled")
        }
        for _again in range(2):
            card = columns["open"].locator(".desk-card").first
            name = card.get_by_role("link").inner_text()
            # Not by its list of choices, which takes the mouse for itself.
            corner = {"x": 5, "y": 5}
            card.drag_to(columns["shipped"], source_position=corner)
            self.expect(columns["shipped"]).to_contain_text(name)
        # Without a mouse.
        card = columns["shipped"].locator(".desk-card", has_text=name)
        box = card.get_by_label(f"Move {name} to")
        self.expect(box).to_be_focused()
        box.select_option("Cancelled")
        card.get_by_role("button", name="Move").press("Enter")
        self.expect(columns["cancelled"]).to_contain_text(name)

    def test_tabs(self):
        self.open_order()
        self.page.locator("#about").scroll_into_view_if_needed()
        about = self.page.locator("#about")
        self.expect(about.get_by_role("listitem").first).to_contain_text("Order")
        about.get_by_role("link", name="Contact").click()
        self.expect(about).to_contain_text("No contact person")
        current = about.locator("[aria-current=page]")
        self.expect(current).to_have_text("Contact")

    def test_running_total(self):
        self.open_order()
        total = self.page.locator("[data-controller=total]")
        prices = [line.unit_price * line.quantity for line in self.order.lines.all()]
        self.expect(total).to_have_text(f"{sum(prices):.2f}")
        first = self.order.lines.first()
        self.page.locator("[name=lines-0-quantity]").fill(str(first.quantity + 1))
        more = sum(prices) + first.unit_price
        self.expect(total).to_have_text(f"{more:.2f}")

    def test_someone_who_may_only_look(self):
        viewer = User.objects.create_user("viewer", password="pw", is_staff=True)
        for name in ("view_deskorder", "view_customer", "view_orderline"):
            viewer.user_permissions.add(
                *viewer.user_permissions.model.objects.filter(codename=name)
            )
        self.page.context.clear_cookies()
        self.page.goto("/admin/")
        self.page.get_by_label("Username").fill("viewer")
        self.page.get_by_label("Password").fill("pw")
        self.page.get_by_role("button", name="Log in").click()
        self.expect(self.page).to_have_url(f"{self.live_server_url}/admin/")
        self.page.goto("/admin/desk/deskorder/")
        self.expect(self.page.locator("td.field-status a")).to_have_count(0)
        self.open_order()
        self.expect(self.page.locator("#notes")).to_contain_text("No notes yet")
        self.expect(self.page.get_by_role("button", name="Add note")).to_have_count(0)
        self.expect(self.page.get_by_role("button", name="Pack")).to_have_count(0)
        self.expect(self.page.get_by_role("button", name="Start over")).to_have_count(0)
