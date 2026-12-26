"""What people type, paste and press, and what is stored for it."""

import datetime
import time
from io import StringIO

from django.core.management import call_command
from django.db.models import Count
from shop.models import Order, Product

from .browser import BrowserTestCase

PASTE = """(element, [type, text]) => {
  const clipboardData = new DataTransfer();
  clipboardData.setData(type, text);
  const options = { clipboardData, bubbles: true, cancelable: true };
  element.dispatchEvent(new ClipboardEvent("paste", options));
}"""

COPY = """html => {
  const parts = { "text/html": new Blob([html], { type: "text/html" }) };
  return navigator.clipboard.write([new ClipboardItem(parts)]);
}"""


class TypingTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()

    def save(self):
        self.page.get_by_role("button", name="Save", exact=True).click()

    def open_order(self):
        order = Order.objects.filter(status="open").first()
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        return order

    def add_product(self):
        self.page.goto("/admin/shop/product/add/")

    # Dates

    def test_year_of_two_digits(self):
        order = self.open_order()
        self.page.get_by_label("Ordered").press_sequentially("12222026")
        self.page.get_by_label("Required").press_sequentially("122226")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(2026, 12, 22))

    def test_year_of_two_digits_without_zeros(self):
        order = self.open_order()
        self.page.get_by_label("Required").press_sequentially("1/12/40")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(2040, 1, 12))

    def test_following_an_error_selects_the_value(self):
        self.open_order()
        box = self.page.locator("[name=lines-0-quantity]")
        box.fill("0")
        self.save()
        self.page.locator("[role=alert] a").first.press("Enter")
        self.page.keyboard.type("5")
        self.expect(box).to_have_value("5")

    def test_price_typed_while_the_product_is_looked_up(self):
        self.open_order()
        self.page.route(
            "**/autocomplete/**", lambda route: (time.sleep(0.4), route.continue_())
        )
        product = self.page.locator(
            "[data-br-inline-target=item] [role=combobox]"
        ).first
        price = self.page.locator("[name=lines-0-unit_price]")
        product.fill("")
        product.press_sequentially("Ajvar")
        self.page.keyboard.press("Tab")
        price.fill("6.66")
        self.expect(self.page.locator("[name=lines-0-product]")).not_to_have_value("")
        self.page.wait_for_timeout(1500)
        self.expect(product).to_have_value("Ajvar")
        self.expect(price).to_have_value("6.66")

    def test_paste_a_date(self):
        self.open_order()
        box = self.page.get_by_label("Ordered")
        for text, value in [
            ("2026-02-03", "2026-02-03"),
            ("3.2.2026", "2026-02-03"),
            ("2/3/26", "2026-02-03"),
            ("31/02/2026", "2026-02-03"),
        ]:
            box.evaluate(PASTE, ["text", text])
            self.expect(box).to_have_value(value)

    # Lookups

    def test_cleared_required_lookup_stays_empty(self):
        self.open_order()
        box = self.page.get_by_role("combobox", name="Customer")
        box.fill("")
        box.press("Tab")
        self.expect(box).to_have_value("")
        self.save()
        self.expect(self.page.get_by_text("Nothing was saved yet")).to_be_visible()

    def test_choices_stay_inside_a_small_window(self):
        self.page.set_viewport_size({"width": 640, "height": 400})
        self.open_order()
        box = self.page.get_by_role("combobox", name="Customer")
        box.click()
        panel = self.page.locator(".br-options:popover-open")
        self.expect(panel.get_by_role("option").first).to_be_visible()
        edges = panel.bounding_box()
        self.assertGreaterEqual(edges["y"], 0)
        self.assertLessEqual(edges["y"] + edges["height"], 400)

    def test_type_right_after_adding_a_line(self):
        self.open_order()
        self.page.get_by_role("button", name="Add order line").click()
        self.page.keyboard.type("Ajvar")
        box = self.page.get_by_role("combobox", name="Product").last
        self.expect(box).to_have_value("Ajvar")
        self.expect(self.page.get_by_role("option", name="Ajvar")).to_be_visible()
        self.page.keyboard.press("Enter")
        price = Product.objects.get(name="Ajvar").unit_price
        self.expect(self.page.get_by_label("Unit price").last).to_have_value(str(price))

    # Enter

    def test_enter_goes_to_the_next_line(self):
        order = self.open_order()
        count = order.lines.count()
        quantities = self.page.get_by_label("Quantity")
        self.expect(quantities).to_have_count(count)
        quantities.last.fill("7")
        quantities.last.press("Enter")
        self.expect(quantities).to_have_count(count + 1)
        # A new row begins with what it's about.
        self.expect(
            self.page.get_by_role("combobox", name="Product").last
        ).to_be_focused()
        self.page.get_by_label("Quantity").nth(count - 1).focus()
        self.page.keyboard.press("Enter")
        self.expect(quantities.last).to_be_focused()
        self.page.keyboard.press("Enter")
        self.expect(quantities).to_have_count(count + 1)

    def test_a_new_form_is_ready_to_type_in(self):
        self.add_product()
        self.expect(self.page.get_by_label("Name")).to_be_focused()

    # Rich text

    def open_text(self, html):
        product = Product.objects.get(name="Ajvar")
        Product.objects.filter(pk=product.pk).update(description=html)
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        editor = self.page.locator("trix-editor")
        self.expect(editor).to_be_visible()
        return editor

    def stored_text(self):
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        return Product.objects.get(name="Ajvar").description

    def test_editing_keeps_headings_it_has_no_button_for(self):
        editor = self.open_text("<h2>Taste</h2><h3>Heat</h3><div>H<sub>2</sub>O</div>")
        self.expect(editor.locator("h3")).to_have_text("Heat")
        editor.press("Control+End")
        self.page.keyboard.type(" and salt")
        text = self.stored_text()
        for part in ("<h2>Taste</h2>", "<h3>Heat</h3>", "<sub>2</sub>", "and salt"):
            self.assertIn(part, text)

    def test_says_what_editing_would_lose(self):
        self.open_text("<table><tr><td>1</td></tr></table>")
        self.expect(self.page.locator("[data-remark]")).to_contain_text("table")

    def test_links_as_people_type_them(self):
        editor = self.open_text("<div>Ajvar</div>")
        address = self.page.locator("input[name=href]")
        for typed, stored in [
            ("see page 4", None),
            ("example.com/a", "https://example.com/a"),
            ("ana@example.com", "mailto:ana@example.com"),
            ("/parks/4/", "/parks/4/"),
        ]:
            # The cursor is placed a moment after a link was added, and Trix hears of a
            # selection a moment later. No hand is that fast.
            self.page.wait_for_timeout(100)
            editor.press("Control+A")
            self.page.wait_for_timeout(100)
            editor.press("Control+k")
            address.fill(typed)
            address.press("Enter")
            if stored:
                link = editor.locator("a")
                self.expect(link).to_have_attribute("href", stored)
            else:
                self.page.wait_for_function(
                    "document.querySelector('input[name=href]').validationMessage"
                    ".includes('address')"
                )
                self.expect(address).to_be_visible()
                address.press("Escape")

    def test_pasted_files_are_left_out(self):
        editor = self.open_text("<div>Ajvar</div>")
        editor.click()
        permissions = ["clipboard-read", "clipboard-write"]
        self.page.context.grant_permissions(permissions)
        html = '<div>Hot<img src="file:///C:/a.png"> stuff</div>'
        self.page.evaluate(COPY, html)
        self.page.keyboard.press("Control+v")
        self.expect(editor).to_contain_text("stuff")
        self.expect(editor.locator("img")).to_have_count(0)

    # Pop-ups

    def open_category_popup(self):
        self.add_product()
        self.page.get_by_role("link", name="Add another category").click()
        frame = self.page.frame_locator(".br-dialog iframe")
        self.expect(frame.get_by_label("Name")).to_be_focused()
        return frame

    def test_escape_closes_a_popup(self):
        self.open_category_popup()
        self.page.keyboard.press("Escape")
        self.expect(self.page.locator(".br-dialog")).to_have_count(0)

    def test_popup_asks_before_dropping_what_was_typed(self):
        frame = self.open_category_popup()
        frame.get_by_label("Name").fill("Tea")
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.page.get_by_role("button", name="Close").click()
        self.expect(frame.get_by_label("Name")).to_have_value("Tea")
        self.page.once("dialog", lambda dialog: dialog.accept())
        frame.get_by_label("Name").press("Escape")
        self.expect(self.page.locator(".br-dialog")).to_have_count(0)

    # Search box

    def test_enter_opens_the_first_result(self):
        self.page.goto("/admin/")
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("Ajvar")
        self.page.keyboard.press("Enter")
        self.expect(self.heading("Ajvar")).to_be_visible()

    def test_enter_waits_for_the_results_of_what_was_typed(self):
        held = []
        self.page.route("**/search/?&term=&*", lambda route: held.append(route))
        self.page.goto("/admin/")
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("Ajvar")
        self.page.keyboard.press("Enter")
        # What the empty box asked for arrives only now.
        for route in held:
            route.fulfill(
                json={"results": [{"id": '{"url": "/admin/shop/tag/"}', "text": "T"}]}
            )
        self.expect(self.heading("Ajvar")).to_be_visible()
        self.assertEqual(len(held), 1)

    # Text editor

    def open_editor(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_role("tab", name="Description").click()
        editor = self.page.locator("trix-editor")
        self.expect(editor).to_be_visible()
        return editor

    def test_format_text_with_the_keyboard(self):
        editor = self.open_editor()
        editor.click()
        self.page.keyboard.press("Shift+Tab")
        self.expect(self.page.locator("trix-toolbar button:focus")).to_have_attribute(
            "data-trix-attribute", "bold"
        )
        self.page.keyboard.press("ArrowRight")
        self.page.keyboard.press("Enter")
        editor.focus()
        self.page.keyboard.type("Hot")
        self.expect(editor.locator("em")).to_have_text("Hot")

    def test_link_without_a_scheme(self):
        editor = self.open_editor()
        editor.click()
        self.page.keyboard.type("our shop")
        self.page.keyboard.press("Control+a")
        self.page.keyboard.press("Control+k")
        self.expect(self.page.locator(".br-palette")).to_be_hidden()
        self.page.keyboard.type("example.com")
        self.page.keyboard.press("Enter")
        self.expect(editor.locator("a")).to_have_attribute(
            "href", "https://example.com"
        )

    def test_paste_a_table(self):
        editor = self.open_editor()
        editor.click()
        permissions = ["clipboard-read", "clipboard-write"]
        self.page.context.grant_permissions(permissions)
        table = "<table><tr><td>Size</td><td>Weight</td></tr></table>"
        self.page.evaluate(COPY, table)
        self.page.keyboard.press("Control+v")
        self.expect(editor).to_contain_text("Size | Weight")

    def test_row_action_keeps_the_place_in_the_list(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/order/")
        self.page.get_by_role("button", name="Mark as shipped").last.click()
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_in_viewport()
        self.assertGreater(self.page.evaluate("window.scrollY"), 50)

    def test_the_list_is_where_it_was_after_a_save(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/product/")
        self.page.locator("#list tbody th a, #list tbody a").last.click()
        self.expect(self.page.get_by_label("Name", exact=True)).to_be_visible()
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_in_viewport()
        self.assertGreater(self.page.evaluate("window.scrollY"), 50)

    def test_the_list_moves_just_before_the_next_page_shows(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/product/")
        # As when a picture above arrives while the next page's styles are loading.
        self.page.evaluate(
            """() => addEventListener("turbo:before-render", (event) => {
              event.preventDefault();
              scrollBy(0, -20);
              setTimeout(event.detail.resume, 200);
            }, { once: true })"""
        )
        self.page.locator("#list tbody a").last.click()
        self.expect(self.page.get_by_label("Name", exact=True)).to_be_visible()
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_in_viewport()
        self.assertGreater(self.page.evaluate("window.scrollY"), 50)

    def test_the_list_moves_while_the_next_page_loads_its_styles(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/product/")

        def answer_late(route):
            self.page.wait_for_timeout(300)
            route.continue_()

        self.page.route("**/*.css", answer_late)
        # The address is the next page's by then.
        self.page.evaluate(
            """() => {
              const push = history.pushState;
              history.pushState = function (...args) {
                push.apply(this, args);
                history.pushState = push;
                window.wasList = !!document.getElementById("list");
                scrollBy(0, -20);
              };
            }"""
        )
        self.page.locator("#list tbody a").last.click()
        self.expect(self.page.get_by_label("Name", exact=True)).to_be_visible()
        self.assertTrue(self.page.evaluate("window.wasList"))
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_in_viewport()
        self.assertGreater(self.page.evaluate("window.scrollY"), 50)

    # Rounds with faster typing and more pasting

    def test_date_without_zeros(self):
        order = self.open_order()
        self.page.get_by_label("Required").press_sequentially("1/5/2099")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(2099, 1, 5))

    def test_paste_that_is_no_date(self):
        self.open_order()
        box = self.page.get_by_label("Required")
        box.evaluate(PASTE, ["text", "next Friday"])
        self.expect(self.page.get_by_role("alert")).to_contain_text("next Friday")
        box.evaluate(PASTE, ["text", "2027-01-05"])
        self.expect(self.page.get_by_role("alert")).to_have_count(0)

    def test_paste_several_cells_into_a_number(self):
        self.open_order()
        box = self.page.get_by_label("Quantity").first
        before = box.input_value()
        for text in ["10\n120", "10\t120", "10\r\n120\r\n"]:
            box.evaluate(PASTE, ["text", text])
            self.expect(self.page.get_by_role("alert")).to_contain_text("more than one")
            self.expect(box).to_have_value(before)

    def test_type_after_adding_a_link(self):
        self.add_product()
        editor = self.page.locator("trix-editor")
        editor.click()
        self.page.keyboard.type("See ")
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("example.com")
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(100)
        self.page.keyboard.type(" for more")
        self.expect(editor).to_have_text("See https://example.com for more")
        self.expect(editor.locator("a")).to_have_text("https://example.com")

    def test_enter_in_a_product_goes_to_the_next_line(self):
        order = Order.objects.annotate(n=Count("lines")).filter(n__gt=1).first()
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        boxes = self.page.locator("tbody").get_by_role("combobox", name="Product")
        boxes.first.click()
        self.expect(boxes.first).to_have_attribute("aria-expanded", "true")
        self.page.keyboard.press("Enter")
        self.expect(boxes.nth(1)).to_be_focused()

    def test_price_follows_the_product(self):
        olives = Product.objects.get(name="Olives")
        ajvar = Product.objects.get(name="Ajvar")
        order = self.open_order()
        order.lines.all().delete()
        order.lines.create(product=ajvar, unit_price="1.50", quantity=1)
        self.page.reload()
        box = self.page.locator("tbody").get_by_role("combobox", name="Product").first
        price = self.page.get_by_label("Unit price").first

        def pick(name):
            box.fill(name)
            self.expect(self.page.get_by_role("option", name=name)).to_be_visible()
            self.page.keyboard.press("Enter")

        # The same one again keeps the special price.
        pick("Ajvar")
        self.page.wait_for_timeout(400)
        self.expect(price).to_have_value("1.50")
        # Saving doesn't get ahead of the new price.
        pick("Olives")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        line = order.lines.get()
        self.assertEqual((line.product, line.unit_price), (olives, olives.unit_price))

        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        pick("Ajvar")
        self.expect(self.page.get_by_text(f"Was {olives.unit_price}")).to_be_visible()
