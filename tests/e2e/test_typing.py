"""What people type, paste and press, and what is stored for it."""

import datetime
import os
import time
from io import StringIO
from urllib.parse import parse_qsl

from django.core.management import call_command
from django.db.models import Count
from django.test import tag
from shop.models import Customer, Order, Product

from .browser import BrowserTestCase, browser_options

PASTE = """(element, [type, text]) => {
  const clipboardData = new DataTransfer();
  clipboardData.setData(type, text);
  const event = new Event("paste", { bubbles: true, cancelable: true });
  // Firefox leaves it empty when a script gives it to a ClipboardEvent.
  Object.defineProperty(event, "clipboardData", { value: clipboardData });
  element.dispatchEvent(event);
}"""

# Remembers which boxes said that they changed.
WATCH = """() => {
  window.changes = [];
  document.addEventListener("change", ({ target }) => changes.push(target.name));
}"""

# How often a choice was changed, and what would be sent.
COUNT_CHANGES = """() => {
  window.changes = 0;
  document.addEventListener("change", (event) => {
    if (event.target.matches("select")) window.changes += 1;
  });
}"""
CUSTOMER = """() => {
  const select = document.querySelector("[name=customer]");
  return [new FormData(select.form).getAll("customer"), window.changes];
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

    def type_date(self, box, keys):
        """
        Someone in a hurry types only digits. In WebKit they have to go on to the next part
        themselves, or all digits end up in the first one.
        """
        box.focus()
        parts = [keys]
        if self.browser.browser_type.name == "webkit" and keys.isdigit():
            parts = [keys[:2], keys[2:4], keys[4:]]
        self.page.keyboard.type(parts[0])
        for part in parts[1:]:
            self.page.keyboard.press("ArrowRight")
            self.page.keyboard.type(part)

    @tag("browsers")
    def test_year_of_two_digits(self):
        order = self.open_order()
        self.type_date(self.page.get_by_label("Ordered"), "12222026")
        self.type_date(self.page.get_by_label("Required"), "122226")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(2026, 12, 22))

    @tag("browsers")
    def test_year_of_two_digits_without_zeros(self):
        order = self.open_order()
        self.page.get_by_label("Required").press_sequentially("1/12/40")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(2040, 1, 12))

    # Years before 100, which only become 20.. or 19.. when typed with two digits

    def open_old_order(self, **dates):
        """An order with old years in it, and its page."""
        order = Order.objects.filter(status="open").first()
        # An order can't be required before it was made.
        dates = {"ordered": "0026-01-01", **dates}
        Order.objects.filter(pk=order.pk).update(**dates)
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.page.evaluate(WATCH)
        return order

    def assert_sends(self, order, press=None, submit=None, **dates):
        """Check what the browser sends, and what's stored for it."""
        with self.page.expect_request(lambda request: request.method == "POST") as sent:
            if press:
                self.page.keyboard.press(press)
            else:
                (submit or self.save)()
        values = dict(parse_qsl(sent.value.post_data, keep_blank_values=True))
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        self.assertEqual({name: values[name] for name in dates}, dates)
        order.refresh_from_db()
        stored = {name: getattr(order, name).isoformat() for name in dates}
        self.assertEqual(stored, dates)

    def test_old_years_stay_when_something_else_is_edited(self):
        for ordered, required, new_price in [
            ("0026-01-02", "0099-03-04", "7.77"),
            ("0068-01-02", "0069-03-04", "8.88"),
        ]:
            with self.subTest(ordered=ordered, required=required):
                order = self.open_old_order(ordered=ordered, required=required)
                price = self.page.get_by_label("Unit price").first
                price_name = price.get_attribute("name")
                price.fill(new_price)
                price.press("Tab")
                self.assertEqual(self.page.evaluate("changes"), [price_name])
                self.assert_sends(order, ordered=ordered, required=required)
                self.assertTrue(order.lines.filter(unit_price=new_price).exists())

    def test_old_year_stays_when_its_box_is_only_visited(self):
        order = self.open_old_order(required="0026-01-02")
        box = self.page.get_by_label("Required")
        box.focus()
        self.page.get_by_label("Ordered").focus()
        self.expect(box).to_have_value("0026-01-02")
        box.click()
        self.page.get_by_role("combobox", name="Customer").focus()
        self.expect(box).to_have_value("0026-01-02")
        self.assertEqual(self.page.evaluate("changes"), [])
        self.assert_sends(order, required="0026-01-02")

    def test_old_year_stays_when_its_box_sends_the_form(self):
        order = self.open_old_order(required="0026-01-02")
        self.page.get_by_label("Required").focus()
        self.assert_sends(order, "Enter", required="0026-01-02")

    def test_old_year_stays_when_only_the_day_is_typed(self):
        order = self.open_old_order(required="0026-01-02")
        box = self.page.get_by_label("Required")
        box.focus()
        self.page.keyboard.press("ArrowRight")
        # Also when the box was incomplete for a moment.
        self.page.keyboard.press("Backspace")
        self.page.keyboard.type("26")
        self.expect(box).to_have_value("0026-01-26")
        self.assert_sends(order, required="0026-01-26")

    def test_year_typed_with_four_digits_stays(self):
        for keys in ["01020026", "1/2/0026"]:
            with self.subTest(keys=keys):
                order = self.open_old_order(required=None)
                self.type_date(self.page.get_by_label("Required"), keys)
                self.assert_sends(order, "Enter", required="0026-01-02")

    def test_pasted_old_year_stays(self):
        order = self.open_old_order(required=None)
        box = self.page.get_by_label("Required")
        # What was typed before it no longer counts.
        for keys in ["01/05/2027", "010226"]:
            box.fill("")
            self.type_date(box, keys)
            box.evaluate(PASTE, ["text", "0026-01-02"])
            box.press("Tab")
            self.page.get_by_label("Ordered").focus()
            self.expect(box).to_have_value("0026-01-02")
        self.assert_sends(order, required="0026-01-02")

    def test_picked_or_reset_old_year_stays(self):
        self.open_old_order(required="0026-01-02")
        box = self.page.get_by_label("Required")
        pick = """box => {
          box.value = "0026-01-02";
          box.dispatchEvent(new Event("input", { bubbles: true }));
        }"""
        for keys in ["01/05/2027", "010226"]:
            for put_back in [pick, "box => box.form.reset()"]:
                with self.subTest(keys=keys, put_back=put_back):
                    box.focus()
                    self.type_date(box, keys)
                    box.evaluate(put_back)
                    self.page.get_by_label("Ordered").focus()
                    self.expect(box).to_have_value("0026-01-02")

    @tag("browsers")
    def test_two_digits_are_a_short_year(self):
        # Firefox doesn't tell when the same year as before is typed over it.
        is_firefox = self.browser.browser_type.name == "firefox"
        old = "0027-03-04" if is_firefox else "0026-03-04"
        for keys, value in [
            ("010226", "2026-01-02"),
            ("011005", "2005-01-10"),
            ("010268", "2068-01-02"),
            ("010269", "1969-01-02"),
        ]:
            for key in ["Tab", "Enter"]:
                with self.subTest(keys=keys, key=key):
                    order = self.open_old_order(required=old)
                    box = self.page.get_by_label("Required")
                    self.type_date(box, keys)
                    if key == "Tab":
                        # Out of the year, and then out of the box.
                        self.page.keyboard.press("Tab")
                        self.page.keyboard.press("Tab")
                        self.expect(box).not_to_be_focused()
                        self.expect(box).to_have_value(value)
                        self.assert_sends(order, required=value)
                    else:
                        self.assert_sends(order, "Enter", required=value)

    def test_two_digits_typed_into_the_year_alone(self):
        self.open_old_order(required="2031-01-02")
        box = self.page.get_by_label("Required")
        box.focus()
        # Firefox changes the box only on the way to another part of it.
        for key in ["ArrowRight", "ArrowRight", "2", "6", "ArrowLeft"]:
            self.page.keyboard.press(key)
        self.expect(box).to_have_value("0026-01-02")
        # Going back to correct the day doesn't undo that.
        for key in ["ArrowUp", "1", "5"]:
            self.page.keyboard.press(key)
        self.page.get_by_label("Ordered").click()
        self.expect(box).to_have_value("2026-01-15")

    def test_two_digits_where_the_year_comes_first(self):
        browser, options = self.browser, {}
        name = browser.browser_type.name
        if name == "firefox":
            self.skipTest("Playwright's Firefox only has date boxes in English.")
        elif name == "webkit":
            options["locale"] = "sv-SE"
        else:
            # The boxes go by the language of the browser itself.
            _, start = browser_options()
            env = {**os.environ, "LANGUAGE": "sv"}
            browser = browser.browser_type.launch(**start, env=env)
            self.addCleanup(browser.close)
        context = browser.new_context(
            base_url=self.live_server_url,
            storage_state=self.page.context.storage_state(),
            **options,
        )
        self.addCleanup(context.close)
        self.page = context.new_page()
        for between in ["Tab", "ArrowRight"]:
            for year, value in [("26", "2026-01-05"), ("0026", "0026-01-05")]:
                with self.subTest(between=between, year=year):
                    self.open_old_order(required=None)
                    box = self.page.locator("[name=required]")
                    box.focus()
                    self.page.keyboard.type(year)
                    self.page.keyboard.press(between)
                    self.page.keyboard.type("01")
                    if name == "webkit":  # See type_date().
                        self.page.keyboard.press("ArrowRight")
                    self.page.keyboard.type("05")
                    self.page.locator("[name=ordered]").focus()
                    self.expect(box).to_have_value(value)

    def test_shift_belongs_to_the_next_key(self):
        """To go back with Tab, and for the slash on many keyboards."""
        for keys, value in [("010226", "2026-01-02"), ("1/5/2027", "2027-01-05")]:
            with self.subTest(keys=keys):
                self.open_old_order(required="2031-03-04")
                box = self.page.get_by_label("Required")
                self.type_date(box, keys)
                # Through the other parts of the box, and out of it.
                for _ in range(4):
                    self.page.keyboard.press("Shift+Tab")
                self.expect(box).not_to_be_focused()
                self.expect(box).to_have_value(value)

    def test_half_a_date_is_not_sent(self):
        order = self.open_old_order(required="0026-01-02")
        box = self.page.get_by_label("Required")
        box.focus()
        self.page.keyboard.press("Backspace")
        self.save()
        self.assertTrue(box.evaluate("box => box.validity.badInput"))
        order.refresh_from_db()
        self.assertEqual(order.required, datetime.date(26, 1, 2))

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

    # With real keys: the box also remembers what was typed, and reads it when it's left.

    def paste_with_the_keyboard(self, box, typed=""):
        self.copy("2026-12-25")
        box.focus()
        if typed:
            self.page.keyboard.type(typed)
            self.expect(box).to_have_value("2027-01-15")
        self.page.keyboard.press("ControlOrMeta+v")
        self.expect(box).to_have_value("2026-12-25")

    def submit_by_script(self):
        self.page.evaluate("document.activeElement.form.requestSubmit()")

    @tag("browsers")
    def test_pasted_date_replaces_a_typed_one_on_leaving(self):
        order = self.open_order()
        box = self.page.get_by_label("Required")
        self.paste_with_the_keyboard(box, typed="01/15/2027")
        self.page.get_by_role("combobox", name="Customer").focus()
        self.expect(box).not_to_be_focused()
        self.expect(box).to_have_value("2026-12-25")
        self.assert_sends(order, required="2026-12-25")

    @tag("browsers")
    def test_pasted_date_replaces_a_typed_one_on_saving(self):
        order = self.open_order()
        self.paste_with_the_keyboard(self.page.get_by_label("Required"), "01/15/2027")
        self.assert_sends(order, required="2026-12-25")

    @tag("browsers")
    def test_pasted_date_replaces_a_typed_one_while_still_in_the_box(self):
        order = self.open_order()
        box = self.page.get_by_label("Required")
        self.paste_with_the_keyboard(box, typed="01/15/2027")
        self.expect(box).to_be_focused()
        self.assert_sends(order, submit=self.submit_by_script, required="2026-12-25")

    @tag("browsers")
    def test_pasted_date_without_typing_first(self):
        order = self.open_order()
        box = self.page.get_by_label("Required")
        self.paste_with_the_keyboard(box)
        self.assert_sends(order, submit=self.submit_by_script, required="2026-12-25")

    def test_typed_date_while_still_in_the_box(self):
        order = self.open_order()
        box = self.page.get_by_label("Required")
        box.press_sequentially("1/5/2099")
        self.assert_sends(order, submit=self.submit_by_script, required="2099-01-05")

    def test_typed_date_stays_after_pasting_something_else(self):
        order = self.open_order()
        box = self.page.get_by_label("Required")
        box.press_sequentially("1/5/2099")
        box.evaluate(PASTE, ["text", "next Friday"])
        self.expect(self.page.get_by_role("alert")).to_contain_text("next Friday")
        self.assert_sends(order, submit=self.submit_by_script, required="2099-01-05")

    # Lookups

    def test_cleared_required_lookup_stays_empty(self):
        self.open_order()
        box = self.page.get_by_role("combobox", name="Customer")
        box.fill("")
        box.press("Tab")
        self.expect(box).to_have_value("")
        self.save()
        self.expect(self.page.get_by_text("Nothing was saved yet")).to_be_visible()

    def open_customers(self):
        """The box, the ID that's chosen, and one of the others in the open list."""
        order = self.open_order()
        self.page.evaluate(COUNT_CHANGES)
        box = self.page.get_by_role("combobox", name="Customer")
        self.expect(box).to_have_value(order.customer.company)
        box.click()
        other = Customer.objects.exclude(pk=order.customer_id).order_by("company")[0]
        option = self.page.get_by_role("option", name=other.company, exact=True)
        self.expect(option).to_be_visible()
        return box, order.customer, other, option

    @tag("browsers")
    def test_only_the_main_button_chooses(self):
        for button in ["right", "middle"]:
            with self.subTest(button=button):
                box, customer, _, option = self.open_customers()
                option.click(button=button)
                self.expect(box).to_have_value(customer.company)
                self.assertEqual(self.page.evaluate(CUSTOMER), [[str(customer.pk)], 0])
                # The list is still there, for the keyboard too.
                self.expect(option).to_be_visible()
                self.expect(box).to_be_focused()
                box.press("Escape")
                self.expect(option).to_be_hidden()
                self.expect(box).to_have_value(customer.company)
        with self.subTest(button="left"):
            box, _, other, option = self.open_customers()
            option.click()
            self.expect(box).to_have_value(other.company)
            self.expect(option).to_be_hidden()
            self.assertEqual(self.page.evaluate(CUSTOMER), [[str(other.pk)], 1])

    def test_a_middle_click_pastes_nothing(self):
        """On Linux, it pastes what was selected last into the box that has the focus."""
        self.open_order()
        self.page.get_by_role("combobox", name="Product").first.click(click_count=3)
        self.page.keyboard.press("Escape")
        box, customer, _, option = self.open_customers()
        option.click(button="middle")
        self.page.wait_for_timeout(300)  # Pasting would start a search.
        self.expect(box).to_have_value(customer.company)
        self.expect(option).to_be_visible()

    def test_control_click_chooses_except_on_a_mac(self):
        """There, it's how to right-click, but the browser reports the main button."""
        for platform, chooses in [("MacIntel", False), ("Win32", True)]:
            with self.subTest(platform=platform):
                self.page.add_init_script(
                    "Object.defineProperty(navigator, 'platform', "
                    f"{{ get: () => '{platform}', configurable: true }})"
                )
                box, customer, other, option = self.open_customers()
                option.click(modifiers=["Control"])
                chosen = other if chooses else customer
                self.expect(box).to_have_value(chosen.company)
                self.assertEqual(
                    self.page.evaluate(CUSTOMER), [[str(chosen.pk)], int(chooses)]
                )

    def test_a_tap_chooses(self):
        context = self.browser.new_context(
            base_url=self.live_server_url,
            has_touch=True,
            storage_state=self.page.context.storage_state(),
        )
        self.addCleanup(context.close)
        self.page = context.new_page()
        box, _, other, option = self.open_customers()
        option.tap()
        self.expect(box).to_have_value(other.company)
        self.assertEqual(self.page.evaluate(CUSTOMER), [[str(other.pk)], 1])

    def test_only_the_main_button_opens_what_was_found(self):
        self.page.goto("/admin/")  # Its scripts have started then.
        self.page.keyboard.press("Control+k")
        box = self.page.get_by_role("combobox", name="Search pages and records")
        box.press_sequentially("trout")
        option = self.page.get_by_role("option", name="Smoked trout")
        for button in ["right", "middle"]:
            option.click(button=button)
            self.expect(box).to_be_focused()
            self.expect(option).to_be_visible()
        option.click()
        self.expect(self.heading("Smoked trout")).to_be_visible()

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
        html = '<div>Hot<img src="file:///C:/a.png"> stuff</div>'
        self.copy(html, "text/html")
        editor.focus()
        self.page.keyboard.press("ControlOrMeta+v")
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
        table = "<table><tr><td>Size</td><td>Weight</td></tr></table>"
        self.copy(table, "text/html")
        editor.focus()
        self.page.keyboard.press("ControlOrMeta+v")
        self.expect(editor).to_contain_text("Size | Weight")

    def test_row_action_keeps_the_place_in_the_list(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/order/")
        self.page.get_by_role("button", name="Mark as shipped").last.click()
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_in_viewport()
        self.assertGreater(self.page.evaluate("window.scrollY"), 50)

    def open_last_row(self):
        self.click_at_rest(self.page.locator("#list tbody a").last)

    def test_the_list_is_where_it_was_after_a_save(self):
        self.page.set_viewport_size({"width": 1100, "height": 400})
        self.page.goto("/admin/shop/product/")
        self.open_last_row()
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
        self.open_last_row()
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
        self.open_last_row()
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
