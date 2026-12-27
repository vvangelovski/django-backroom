"""Browser tests of the example shop. Run with ``tox -e e2e``."""

import re
from io import StringIO
from tempfile import TemporaryDirectory
from unittest import mock

from django.core.management import call_command
from PIL import Image
from shop.admin import OrderAdmin, ProductAdmin
from shop.models import Order, OrderLine, Product, Supplier, Tag

from .browser import BrowserTestCase


class ShopTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()

    def open_product(self, name):
        self.page.get_by_role("link", name="Products").first.click()
        # The home page can link to the same product.
        self.expect(self.heading("Products")).to_be_visible()
        self.page.get_by_role("link", name=name, exact=True).click()
        self.expect(self.heading(name)).to_be_visible()

    def test_navigation_does_not_reload_the_page(self):
        self.page.evaluate("window.stillHere = true")
        self.page.get_by_role("link", name="Orders", exact=True).first.click()
        self.expect(self.heading("Orders")).to_be_visible()
        self.assertTrue(self.page.evaluate("window.stillHere"))

    def test_paging(self):
        self.page.get_by_role("link", name="Products").first.click()
        self.expect(self.heading("Products")).to_be_visible()
        self.click_at_rest(self.page.get_by_role("link", name="Next"))
        self.expect(
            self.page.get_by_label("Pagination").locator("[aria-current]")
        ).to_have_text("2")
        self.expect(self.page.get_by_role("link", name="Next")).to_have_count(0)

    def rows(self):
        return self.page.locator("tbody tr")

    def open_filter(self, title):
        self.page.locator("summary", has_text=title).click()

    def test_search_and_sort_redraw_only_the_list(self):
        self.page.goto("/admin/shop/product/")
        self.page.evaluate("document.querySelector('aside').stillHere = true")
        self.page.get_by_role("searchbox", name="Search").fill("smoked")
        self.page.get_by_role("button", name="Search", exact=True).click()
        self.expect(self.rows()).to_have_count(2)
        self.expect(self.page).to_have_url(
            f"{self.live_server_url}/admin/shop/product/?q=smoked"
        )
        self.page.get_by_role("link", name="Name", exact=True).click()
        self.expect(self.rows().first).to_contain_text("Smoked trout")
        self.expect(
            self.page.get_by_role("link", name="Name", exact=True)
        ).to_be_focused()
        self.assertTrue(self.page.evaluate("document.querySelector('aside').stillHere"))
        self.page.go_back()
        self.expect(self.rows().first).to_contain_text("Smoked cheese")

    def test_filters(self):
        self.page.goto("/admin/shop/product/")
        self.open_filter("Category")
        self.page.get_by_role("link", name="Seafood").click()
        self.expect(self.rows()).to_have_count(4)

        self.open_filter("Unit price")
        panel = self.page.locator("details[open]")
        panel.get_by_label("From").fill("0")
        panel.get_by_label("To").fill("1")
        panel.get_by_role("button", name="Apply").click()
        self.expect(self.page.get_by_text("No products match")).to_be_visible()

        self.page.get_by_role("link", name="Remove filter: unit price").click()
        self.expect(self.rows()).to_have_count(4)
        self.page.get_by_role("link", name="Clear all").click()
        self.expect(self.rows()).to_have_count(20)

    def test_autocomplete_filter_with_the_keyboard(self):
        self.page.goto("/admin/shop/product/")
        self.open_filter("Supplier")
        box = self.page.get_by_role("combobox", name="Search supplier")
        self.expect(box).to_be_focused()
        box.press_sequentially("nord")
        options = self.page.get_by_role("listbox", name="supplier").get_by_role(
            "option"
        )
        self.expect(options).to_have_count(1)
        box.press("ArrowDown")
        box.press("Enter")
        self.expect(
            self.page.locator("summary", has_text="Supplier: Nordlys Provisions")
        ).to_be_visible()

    def test_publish_and_delete_selected(self):
        self.page.goto("/admin/shop/product/?status__exact=draft")
        total = Product.objects.filter(status="draft").count()
        bar = self.page.locator(".br-selection-bar")
        self.expect(bar).to_be_hidden()
        boxes = self.page.get_by_role("checkbox", name="Select ")
        boxes.nth(1).click()
        boxes.nth(3).click(modifiers=["Shift"])
        self.expect(bar).to_contain_text("3 selected")
        self.page.get_by_label("Action").select_option("publish")
        self.page.get_by_role("button", name="Run").click()
        self.expect(self.page.get_by_text("3 published.")).to_be_visible()
        self.expect(self.rows()).to_have_count(total - 3)

    def test_select_all_reaches_every_page_of_a_filtered_list_and_no_more(self):
        category = Product.objects.first().category
        others = set(Product.objects.values_list("pk", flat=True))
        for number in range(5):
            Product.objects.create(
                name=f"Spare {number}", category=category, unit_price=1
            )
        with mock.patch.object(ProductAdmin, "list_per_page", 2):
            self.page.goto("/admin/shop/product/?q=spare")
            self.expect(self.rows()).to_have_count(2)
            self.page.get_by_role("checkbox", name="Select all").check()
            bar = self.page.locator(".br-selection-bar")
            self.expect(bar).to_contain_text("2 selected on this page")
            bar.get_by_role("button", name="Select all 5").click()
            self.expect(bar).to_contain_text("All 5 selected")
            self.page.get_by_label("Action").select_option("delete_selected")
            self.page.get_by_role("button", name="Run").click()
            self.expect(self.page.get_by_text("Products: 5")).to_be_visible()
            self.assertEqual(Product.objects.count(), len(others) + 5)
            self.page.get_by_role("button", name="Yes, I’m sure").click()
            self.expect(self.page.locator(".br-message-success")).to_be_visible()
        self.assertEqual(set(Product.objects.values_list("pk", flat=True)), others)

    def test_edit_in_the_list(self):
        self.page.goto("/admin/shop/shipper/")
        self.page.get_by_label("Phone: Quick Parcel").fill("555 0100")
        self.page.get_by_role("button", name="Save changes").click()
        self.expect(self.page.get_by_text("1 shipper was changed")).to_be_visible()

    def test_sidebar_search(self):
        self.page.get_by_role("searchbox", name="Find a page").fill("supp")
        nav = self.page.get_by_role("navigation", name="Main")
        self.expect(nav.get_by_role("link")).to_have_count(1)
        self.page.keyboard.press("Enter")
        self.expect(self.heading("Suppliers")).to_be_visible()

    def test_menu_button_is_only_for_small_screens(self):
        menu = self.page.get_by_role("button", name="Menu")
        self.expect(menu).to_have_count(0)
        self.page.set_viewport_size({"width": 390, "height": 800})
        orders = self.page.get_by_label("Main").get_by_role(
            "link", name="Orders", exact=True
        )
        self.expect(orders).to_be_hidden()
        menu.click()
        orders.click()
        self.expect(self.heading("Orders")).to_be_visible()

    def test_theme_is_remembered(self):
        self.page.get_by_label("Theme").select_option("dark")
        self.page.reload()
        self.expect(self.page.locator("html")).to_have_attribute("data-theme", "dark")
        self.expect(self.page.get_by_label("Theme")).to_have_value("dark")

    def test_edit_a_product(self):
        self.open_product("Ajvar")
        self.page.get_by_label("Name", exact=True).fill("Hot ajvar")
        self.page.get_by_role("button", name="Remove all").click()
        self.page.get_by_role("list", name="Available").get_by_role(
            "button", name="Vegan"
        ).click()
        self.page.get_by_role("tab", name="Selling").click()
        self.page.get_by_label("Published").check()
        self.page.get_by_label("Available from").fill("2026-12-24")
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("was changed successfully")).to_be_visible()
        self.expect(self.heading("Products")).to_be_visible()

        product = Product.objects.get(name="Hot ajvar")
        self.assertEqual(product.available_from.isoformat(), "2026-12-24")
        self.assertEqual(product.status, "published")
        self.assertEqual(list(product.tags.all()), [Tag.objects.get(name="Vegan")])

    def test_errors_appear_beside_the_field(self):
        self.open_product("Ajvar")
        self.page.get_by_label("Name", exact=True).fill("")
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("This field is required.")).to_be_visible()
        self.expect(self.heading("Ajvar")).to_be_visible()

    def test_warns_about_unsaved_changes(self):
        self.open_product("Ajvar")
        self.page.get_by_label("Name", exact=True).fill("Hot ajvar")
        url = self.page.url
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.page.get_by_role("link", name="Orders", exact=True).first.click()
        self.expect(self.page).to_have_url(url)
        self.expect(self.page.get_by_label("Name", exact=True)).to_have_value(
            "Hot ajvar"
        )
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("link", name="Orders", exact=True).first.click()
        self.expect(self.heading("Orders")).to_be_visible()

    def test_log_out(self):
        self.page.get_by_role("button", name="Log out").click()
        self.expect(self.page.get_by_role("button", name="Log in")).to_be_visible()
        self.page.goto("/admin/shop/product/")
        self.expect(self.page.get_by_role("button", name="Log in")).to_be_visible()

    # Forms

    def save(self, name="Save"):
        self.page.get_by_role("button", name=name, exact=True).click()

    def saved(self):
        self.expect(self.page.get_by_text("successfully")).to_be_visible()

    def tab(self, name):
        self.page.get_by_role("tab", name=name).click()

    def choose(self, box, text):
        box.click()
        box.fill(text)
        self.page.get_by_role("option", name=text).first.click()

    def popup(self):
        return self.page.frame_locator("dialog iframe")

    def make_order(self, *names):
        order = Order.objects.latest("pk")
        order.lines.all().delete()
        for position, name in enumerate(names, start=1):
            product = Product.objects.get(name=name)
            OrderLine.objects.create(
                order=order, product=product, unit_price=1, position=position
            )
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        return order

    def lines(self, order):
        return list(order.lines.values_list("product__name", flat=True))

    def test_add_and_remove_order_lines(self):
        order = self.make_order("Ajvar")
        add = self.page.get_by_role("button", name="Add order line")
        for name in ["Olives", "Salt cod", "Flatbread"]:
            add.click()
            row = self.page.locator("tbody[data-br-inline-target=item]").last
            self.choose(row.get_by_role("combobox"), name)
            row.get_by_label("Unit price").fill("2,50")
        # Later rows move up, or Django would miss the last one.
        self.page.get_by_role("button", name="Remove").nth(1).click()
        self.save()
        self.saved()
        self.assertEqual(self.lines(order), ["Ajvar", "Olives", "Flatbread"])
        self.assertEqual(str(order.lines.last().unit_price), "2.50")

    def test_reorder_lines_by_dragging_and_by_keyboard(self):
        # Playwright's Firefox never hears of a mouse button let go outside the window.
        self.page.set_viewport_size({"width": 1280, "height": 1100})
        order = self.make_order("Ajvar", "Olives", "Salt cod")
        handles = self.page.get_by_role("button", name="Move.")
        handles.nth(0).scroll_into_view_if_needed()
        start, end = handles.nth(0).bounding_box(), handles.nth(2).bounding_box()
        self.page.mouse.move(start["x"] + 9, start["y"] + 9)
        self.page.mouse.down()
        self.page.mouse.move(end["x"] + 9, end["y"] + 40, steps=8)
        self.page.mouse.up()
        self.save("Save and continue editing")
        self.saved()
        self.assertEqual(self.lines(order), ["Olives", "Salt cod", "Ajvar"])

        handles.nth(2).focus()
        self.page.keyboard.press("ArrowUp")
        self.expect(handles.nth(1)).to_be_focused()
        self.save()
        self.expect(self.heading("Orders")).to_be_visible()
        self.assertEqual(self.lines(order), ["Olives", "Ajvar", "Salt cod"])

    def test_conditional_field(self):
        self.open_product("Ajvar")
        self.tab("Selling")
        field = self.page.get_by_role("group", name="Offer ends")
        self.expect(field).to_be_visible()
        self.page.get_by_label("Discontinued").check()
        self.expect(field).to_be_hidden()

    def test_errors_open_the_right_tab(self):
        self.open_product("Ajvar")
        self.tab("Selling")
        self.page.get_by_label("Unit price").fill("lots")
        self.tab("Description")
        self.save()
        link = self.page.get_by_role("link", name="Unit price")
        self.expect(link).to_be_focused()
        self.tab("Description")
        link.click()
        self.expect(self.page.get_by_label("Unit price")).to_be_focused()

    def test_an_address_opens_a_tab(self):
        self.open_product("Ajvar")
        self.expect(self.page.get_by_label("Unit price")).to_be_hidden()
        address = self.page.url
        self.page.goto("about:blank")
        self.page.goto(f"{address}#id_unit_price")
        self.expect(self.page.get_by_label("Unit price")).to_be_visible()

    def test_tab_is_remembered_after_saving(self):
        self.open_product("Ajvar")
        self.tab("Selling")
        self.save("Save and continue editing")
        self.saved()
        self.expect(self.page.get_by_label("Unit price")).to_be_visible()

    def test_rich_text(self):
        Product.objects.filter(name="Ajvar").update(
            description="<table><tr><td>1</td></tr></table>"
        )
        self.open_product("Ajvar")
        self.save("Save and continue editing")
        self.saved()
        # The editor can't show a table, but leaves one alone until it's edited.
        self.assertIn("<table>", Product.objects.get(name="Ajvar").description)
        self.page.get_by_label("Description").last.click()
        self.page.keyboard.press("Control+A")
        self.page.get_by_title("Bold").click()
        self.page.keyboard.type("Smoky")
        self.save()
        self.expect(self.heading("Products")).to_be_visible()
        self.assertIn(
            "<strong>Smoky</strong>", Product.objects.get(name="Ajvar").description
        )

    def test_add_a_related_object_in_a_popup(self):
        self.open_product("Ajvar")
        self.page.get_by_role("link", name="Add another supplier").click()
        self.popup().get_by_label("Name").fill("Fjord & Sons")
        self.popup().get_by_label("Country").fill("Norway")
        self.popup().get_by_role("button", name="Save").click()
        self.expect(self.page.locator("dialog[open]")).to_have_count(0)
        self.expect(self.page.get_by_label("Supplier", exact=True)).to_have_value(
            "Fjord & Sons"
        )
        self.page.get_by_role("link", name="Edit selected supplier").click()
        self.popup().get_by_label("Name").fill("Fjord")
        self.popup().get_by_role("button", name="Save").click()
        self.expect(self.page.get_by_label("Supplier", exact=True)).to_have_value(
            "Fjord"
        )
        self.save()
        self.saved()
        self.assertEqual(
            Product.objects.get(name="Ajvar").supplier,
            Supplier.objects.get(name="Fjord"),
        )

    def test_clear_an_autocomplete(self):
        self.open_product("Ajvar")
        self.page.get_by_role("button", name="Clear").click()
        self.save()
        self.saved()
        self.assertIsNone(Product.objects.get(name="Ajvar").supplier)

    def test_typed_choice_is_never_dropped(self):
        order = Order.objects.exclude(customer__company="Bistro Lumen").latest("pk")
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        box = self.page.get_by_role("combobox", name="Customer")
        box.fill("bistro lumen")
        self.save("Save and continue editing")
        warning = self.page.locator('[data-field="customer"]').get_by_role("alert")
        # The whole name counts as choosing it, once the search has answered.
        self.expect(box).to_have_value("Bistro Lumen")
        self.expect(warning).to_be_hidden()
        self.saved()
        self.page.reload()  # Without the message, so that the next one is new.
        box.fill("kan")
        self.expect(
            self.page.get_by_role("listbox").get_by_role("option")
        ).to_have_count(1)
        box.press("Enter")
        self.expect(box).to_have_value("Kantine Ost")
        box.fill("nobody")
        self.save()
        self.expect(warning).to_be_visible()
        self.expect(box).to_be_focused()
        box.press("Escape")
        self.expect(box).to_have_value("Kantine Ost")
        self.save("Save and continue editing")
        self.saved()
        order.refresh_from_db()
        self.assertEqual(order.customer.company, "Kantine Ost")

    def test_untouched_rows_with_a_computed_default(self):
        self.make_order("Ajvar")
        self.page.reload()
        quantity = OrderLine._meta.get_field("quantity")
        with mock.patch.object(quantity, "default", lambda: 7):
            self.page.reload()
            add = self.page.get_by_role("button", name="Add order line")
            for _ in range(3):
                add.click()
            self.page.get_by_role("button", name="Remove").nth(1).click()
            self.save("Save and continue editing")
            self.saved()
        self.assertEqual(Order.objects.latest("pk").lines.count(), 1)

    def test_long_picker_scrolls(self):
        self.page.goto("/admin/auth/group/add/")
        available = self.page.get_by_role("list", name="Available")
        chosen = self.page.get_by_role("list", name="Chosen")
        self.assertLess(available.bounding_box()["height"], 260)
        self.assertGreater(available.evaluate("e => e.scrollHeight"), 400)
        bottoms = [
            box["y"] + box["height"]
            for box in (available.bounding_box(), chosen.bounding_box())
        ]
        self.assertAlmostEqual(*bottoms, delta=2)

    def test_menu_shows_the_current_page(self):
        self.page.set_viewport_size({"width": 1280, "height": 420})
        self.page.goto("/admin/auth/user/")
        self.expect(self.page.locator(".br-sidebar [aria-current]")).to_be_in_viewport()

    def test_row_buttons_stay_in_sight(self):
        self.make_order("Ajvar")
        self.page.set_viewport_size({"width": 800, "height": 700})
        self.page.goto("/admin/shop/order/")
        self.expect(
            self.page.get_by_role("button", name="Mark as shipped").first
        ).to_be_in_viewport(ratio=0.99)

    def test_order_lines_fit_on_a_phone(self):
        self.make_order("Ajvar")
        self.page.set_viewport_size({"width": 390, "height": 800})
        table = self.page.locator(".br-inline .br-table-wrap")
        self.assertLessEqual(table.evaluate("el => el.scrollWidth - el.clientWidth"), 0)

    # Extras

    def test_row_and_object_actions(self):
        order = self.make_order("Ajvar")
        self.page.get_by_role("button", name="Mark as shipped").click()
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_visible()
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.page.get_by_role("button", name="Refund").click()
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("button", name="Refund").click()
        self.expect(self.page.get_by_text("is refunded")).to_be_visible()

    def test_search_box_for_everything(self):
        self.page.keyboard.press("Control+k")
        box = self.page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()
        box.press_sequentially("trout")
        self.expect(
            self.page.get_by_role("option", name="Smoked trout")
        ).to_be_visible()
        box.press("ArrowDown")
        box.press("Enter")
        self.expect(self.heading("Smoked trout")).to_be_visible()

    def test_charts(self):
        self.page.goto("/admin/")
        chart = self.page.get_by_role("img", name="Sales a month")
        chart.focus()
        self.page.keyboard.press("ArrowRight")
        self.expect(self.page.locator(".br-tooltip:not([hidden])")).to_contain_text(
            "Sales"
        )
        self.expect(self.page.locator(".br-chart svg")).to_have_count(3)

    def test_back_after_an_action_shows_what_is_stored(self):
        order = self.make_order("Ajvar")
        self.page.goto("/admin/shop/order/")
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.page.get_by_label("Status").get_by_label("Open").focus()
        self.page.get_by_role("button", name="Mark as shipped").click()
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_visible()
        # The page from before the action is replaced, so its old values can't return.
        self.page.go_back()
        self.expect(self.page).to_have_url(re.compile("/admin/shop/order/$"))
        self.page.go_forward()
        self.save()
        self.page.wait_for_timeout(500)
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")
        self.assertIsNotNone(order.shipped)

    def test_tab_through_an_order_line(self):
        order = self.make_order("Ajvar")
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.page.get_by_role("button", name="Add order line").click()
        row = self.page.locator("tbody[data-br-inline-target=item]").last
        row.get_by_role("combobox").press_sequentially("olives")
        self.expect(self.page.get_by_role("option")).not_to_have_count(0)
        self.expect(row.get_by_role("option", name="Olives")).to_be_visible()
        keyboard = self.page.keyboard
        keyboard.press("Enter")
        self.expect(row.get_by_role("combobox")).to_have_value("Olives")
        keyboard.press("Tab")
        keyboard.type("3,50")
        keyboard.press("Tab")
        keyboard.type("12")
        # The links that were skipped come after the fields.
        keyboard.press("Tab")
        self.expect(row.get_by_role("button", name="Remove: Olives")).to_be_focused()
        keyboard.press("Tab")
        self.expect(row.get_by_role("link", name="Add another product")).to_be_focused()
        self.save()
        self.saved()
        line = order.lines.get(product__name="Olives")
        self.assertEqual((str(line.unit_price), line.quantity), ("3.50", 12))

    def test_removing_a_line_twice_removes_one(self):
        self.make_order("Ajvar")
        add = self.page.get_by_role("button", name="Add order line")
        add.click()
        add.click()
        rows = self.page.locator("tbody[data-br-inline-target=item]")
        self.expect(rows).to_have_count(3)
        rows.nth(1).get_by_role("button", name="Remove").focus()
        self.page.keyboard.press("Enter")
        self.expect(rows).to_have_count(2)
        self.expect(add).to_be_focused()
        self.expect(self.page.get_by_text("Removed", exact=False)).to_have_count(1)

    def test_double_click_moves_one_tag(self):
        self.open_product("Ajvar")
        chosen = self.page.get_by_role("list", name="Chosen")
        before = chosen.get_by_role("button").count()
        available = self.page.get_by_role("list", name="Available")
        available.get_by_role("button").first.dblclick()
        self.expect(chosen.get_by_role("button")).to_have_count(before + 1)

    def test_half_typed_date_is_refused(self):
        order = self.make_order("Ajvar")
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        box = self.page.get_by_label("Required", exact=False).first
        box.fill("2099-12-24")
        self.save("Save and continue editing")
        self.saved()
        box.focus()
        self.page.keyboard.press("Backspace")
        self.save()
        self.expect(box).to_be_focused()
        order.refresh_from_db()
        self.assertEqual(str(order.required), "2099-12-24")

    def test_resting_on_a_link_does_not_open_it(self):
        self.page.goto("/admin/")
        opened = []
        self.page.on("request", lambda request: opened.append(request.url))
        self.page.get_by_role("link", name="Products").first.hover()
        self.page.wait_for_timeout(400)
        self.assertEqual(opened, [])

    def test_look_up_a_raw_id(self):
        with mock.patch.object(OrderAdmin, "raw_id_fields", ["shipper"]):
            self.page.goto("/admin/shop/order/add/")
            self.page.get_by_role("link", name="Look up").click()
            self.popup().get_by_role("link", name="Overland Freight").click()
        self.expect(self.page.get_by_text("Overland Freight")).to_be_visible()
        self.expect(self.page.get_by_role("textbox", name="Shipper")).not_to_have_value(
            ""
        )

    def test_slug_follows_the_name(self):
        self.page.goto("/admin/shop/category/add/")
        self.page.get_by_label("Name").press_sequentially("Чај & Café")
        self.expect(self.page.get_by_label("Slug")).to_have_value("chaj-cafe")
        self.page.get_by_label("Slug").fill("tea")
        self.page.get_by_label("Name").fill("Coffee")
        self.expect(self.page.get_by_label("Slug")).to_have_value("tea")

    def test_image_preview_and_upload(self):
        with TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            Image.new("RGB", (40, 40), "red").save(f"{media}/new.png")
            self.open_product("Ajvar")
            self.page.locator("input[type=file]").set_input_files(f"{media}/new.png")
            self.expect(self.page.get_by_alt_text("Preview")).to_be_visible()
            self.save()
            self.saved()
        self.assertTrue(Product.objects.get(name="Ajvar").image)

    def test_delete_one(self):
        self.page.goto("/admin/shop/tag/")
        self.page.get_by_role("link", name="Vegan").click()
        self.page.get_by_role("link", name="Delete").click()
        self.page.get_by_role("button", name="Yes, delete").click()
        self.saved()
        self.assertFalse(Tag.objects.filter(name="Vegan").exists())

    # From trying out everyday work in the shop

    def test_skip_link_keeps_edits(self):
        self.open_product("Ajvar")
        self.page.get_by_label("Name", exact=True).fill("Hot ajvar")
        self.page.get_by_role("link", name="Skip to main content").press("Enter")
        self.expect(self.page.locator("main")).to_be_focused()
        self.expect(self.page.get_by_label("Name", exact=True)).to_have_value(
            "Hot ajvar"
        )

    def test_works_under_a_strict_content_policy(self):
        def add_policy(route):
            response = route.fetch()
            policy = "default-src 'self'; img-src 'self' data:"
            headers = {**response.headers, "content-security-policy": policy}
            route.fulfill(response=response, headers=headers)

        blocked = []
        self.page.on("console", lambda message: blocked.append(message.text))
        self.page.route("**/*", add_policy)
        self.page.reload()
        self.open_product("Ajvar")
        self.page.get_by_role("tab", name="Description").click()
        self.expect(self.page.locator("trix-editor")).to_be_visible()
        self.expect(self.page.locator("[data-trix-dialog]")).to_be_hidden()
        # Two libraries add styles that app.css already has. WebKit has its own words for
        # that, and also tells what this policy has nothing to do with.
        known = ["inline style", "apply a stylesheet because its hash", "SharedArray"]
        self.assertEqual(
            [text for text in blocked if not any(one in text for one in known)], []
        )

    def test_enter_saves_the_editable_list(self):
        self.page.goto("/admin/shop/shipper/")
        self.page.get_by_label("Phone: Quick Parcel").fill("555 0100")
        self.page.keyboard.press("Enter")
        self.expect(self.page.get_by_text("1 shipper was changed")).to_be_visible()

    def test_back_button_asks_before_dropping_edits(self):
        self.open_product("Ajvar")
        url = self.page.url
        self.page.get_by_label("Name", exact=True).fill("Hot ajvar")
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.page.evaluate("history.back()")
        self.page.wait_for_timeout(500)
        self.expect(self.page).to_have_url(url)
        self.expect(self.page.get_by_label("Name", exact=True)).to_have_value(
            "Hot ajvar"
        )
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.evaluate("history.back()")
        self.expect(self.heading("Products")).to_be_visible()

    def test_back_does_not_show_abandoned_edits(self):
        self.page.get_by_role("link", name="Shippers").first.click()
        phone = self.page.get_by_label("Phone: Quick Parcel")
        phone.fill("555")
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("link", name="Suppliers").first.click()
        self.expect(self.heading("Suppliers")).to_be_visible()
        self.page.go_back()
        self.expect(phone).to_have_value("")

    def test_back_after_a_search_shows_a_finished_list(self):
        self.page.goto("/admin/shop/product/")
        box = self.page.get_by_role("searchbox", name="Search")
        box.fill("rye")
        box.press("Enter")
        self.expect(self.rows()).to_have_count(1)
        self.expect(self.page).to_have_url(
            f"{self.live_server_url}/admin/shop/product/?q=rye"
        )
        # Turbo stores the page for Back just after it changes the address.
        self.page.wait_for_timeout(500)
        self.page.go_back()
        self.expect(self.rows()).to_have_count(20)
        self.expect(box).to_have_value("")
        self.expect(self.page.locator("turbo-frame[busy]")).to_have_count(0)

    def test_next_page_starts_at_the_top(self):
        self.page.set_viewport_size({"width": 1000, "height": 500})
        self.page.goto("/admin/shop/product/")
        self.click_at_rest(self.page.get_by_role("link", name="Next"))
        self.expect(self.page.get_by_label("Pagination")).to_contain_text("Previous")
        self.expect(self.rows().first).to_be_in_viewport()

    def test_run_needs_an_action(self):
        self.page.goto("/admin/shop/product/")
        self.page.get_by_role("checkbox", name="Select ").nth(1).click()
        run = self.page.get_by_role("button", name="Run")
        self.expect(run).to_be_disabled()
        self.page.get_by_label("Action").select_option("publish")
        self.expect(run).to_be_enabled()

    def test_row_buttons_cover_nothing_on_a_phone(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("/admin/shop/order/")
        row = page.locator("tbody tr").filter(has_text="Open").first
        button = row.get_by_role("button", name="Mark as shipped")
        self.expect(button).to_have_count(1)
        name = row.locator(".br-row-name").bounding_box()
        status = row.locator(".field-status").bounding_box()
        box = button.bounding_box()
        self.assertLessEqual(box["x"] + box["width"], name["x"] + name["width"])
        self.assertGreaterEqual(status["x"], name["x"] + name["width"] - 1)
        self.assertLess(status["x"] + status["width"], 390)

    def test_links_beside_a_choice_in_a_table(self):
        order = Order.objects.filter(lines__isnull=False).first()
        page = self.page
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        links = page.locator("[data-br-inline-target=item] .br-related-actions").first
        page.get_by_label("Customer").first.focus()
        page.mouse.move(0, 0)
        self.expect(links).to_have_css("opacity", "0")
        # Also for someone who gets there with Tab.
        links.get_by_role("link", name="Edit selected product").focus()
        self.expect(links).to_have_css("opacity", "1")
