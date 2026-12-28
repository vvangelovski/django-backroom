"""
Working with the keyboard alone, and what a page tells a screen reader. What only a person can
judge is in docs/project/contributing.md, "With a screen reader".
"""

import re
from io import StringIO
from urllib.parse import parse_qs

from django.contrib.admin.models import LogEntry
from django.core.management import call_command
from django.test import tag
from shop.models import Customer, Order, OrderLine, Product

from .browser import BrowserTestCase
from .test_held_answers import Held

PHONE = {"width": 390, "height": 844}
# A window of 1280 by 1024, zoomed in to 400%.
ZOOMED = {"width": 320, "height": 256}

# What's wrong with the place that has the focus, for someone who has to see it.
UNSEEN = """() => {
  const element = document.activeElement;
  const style = getComputedStyle(element);
  const hasRing = style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
  const { left, right, top, bottom } = element.getBoundingClientRect();
  const text = element.textContent.trim().slice(0, 40);
  const name = element.id || element.name || text || element.tagName;
  // Inside a date box, WebKit marks the part that has the focus itself, and Chromium the
  // button of the calendar.
  const isInside = element.type === "date" && !element.matches(":focus-visible");
  if (!hasRing && !isInside) return `${name} shows no focus`;
  const isInWindow = bottom > 0 && right > 0 && top < innerHeight && left < innerWidth;
  if (!isInWindow) return `${name} is out of sight: ${left}, ${top}`;
  const bar = document.querySelector(".br-form-buttons");
  if (!bar?.closest("form").contains(element) || bar.contains(element)) return "";
  // All of it. A table can be higher than the window.
  return top >= bar.getBoundingClientRect().top - 1 ? `${name} is behind the buttons` : "";
}"""
# Of everything on the page but what's in a <template>.
REPEATED_IDS = """() => {
  const ids = [...document.querySelectorAll("[id]")].map((element) => element.id);
  return ids.filter((id, index) => ids.indexOf(id) !== index);
}"""
# Attributes that name an element which isn't there.
LOOSE_ENDS = """() => {
  const found = [];
  for (const name of ["for", "aria-labelledby", "aria-describedby", "aria-controls"]) {
    for (const element of document.querySelectorAll(`[${name}]`)) {
      for (const id of element.getAttribute(name).split(/\\s+/).filter(Boolean)) {
        if (!document.getElementById(id)) found.push(`${name}=${id}`);
      }
    }
  }
  return found;
}"""
BEHIND_THE_DIALOG = """() => {
  const { activeElement: element } = document;
  return element !== document.body && !element.closest("dialog");
}"""


class KeyboardTestCase(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        self.keyboard = self.page.keyboard

    def assert_seen(self):
        """The place with the focus is in sight. WebKit scrolls to it a moment later."""
        for _ in range(20):
            problem = self.page.evaluate(UNSEEN)
            if not problem:
                return
            self.page.wait_for_timeout(50)
        self.fail(problem)

    def tab_to(self, target, key="Tab", most=80):
        """Presses Tab until it's there, and looks at each stop on the way."""
        for _ in range(most):
            self.keyboard.press(key)
            self.assert_seen()
            if target.evaluate("(element) => element === document.activeElement"):
                return
        self.fail(f"{key} never got to {target}")

    def button(self, name):
        return self.page.get_by_role("button", name=name, exact=True)

    def box(self, name):
        return self.page.locator(f"[name={name}]")

    def described(self, box):
        """What's read out after the name of a box."""
        return box.evaluate(
            """(box) => (box.getAttribute("aria-describedby") ?? "").split(" ")
              .map((id) => document.getElementById(id)?.textContent.trim()).join(" ")"""
        )

    def open_order(self):
        order = Order.objects.filter(status="open").latest("pk")
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.expect(self.heading("Change order")).to_be_visible()
        return order

    def save_with_mistakes(self):
        self.button("Save").click()
        self.expect(self.page.get_by_text("Nothing was saved yet")).to_be_visible()


@tag("browsers")
class KeyboardTests(KeyboardTestCase):
    def test_from_logging_in_to_a_saved_order(self):
        """Nothing but keys, from the first page to the last."""
        page, keyboard = self.page, self.keyboard
        page.context.clear_cookies()
        page.goto("/admin/shop/order/")
        self.expect(page.get_by_label("Username")).to_be_focused()
        keyboard.type("root")
        keyboard.press("Tab")
        self.expect(page.get_by_label("Password")).to_be_focused()
        keyboard.type("pw")
        keyboard.press("Enter")
        self.expect(self.heading("Orders")).to_be_visible()
        page.wait_for_load_state()

        # Past the menu, and to the orders that are open.
        keyboard.press("Tab")
        self.expect(
            page.get_by_role("link", name="Skip to main content")
        ).to_be_focused()
        keyboard.press("Enter")
        self.expect(page.locator("main")).to_be_focused()
        status = page.locator("summary", has_text="Status")
        self.tab_to(status)
        keyboard.press("Enter")
        self.expect(page.get_by_role("checkbox", name="Open")).to_be_focused()
        keyboard.press("Space")
        self.tab_to(page.get_by_role("button", name="Apply").first)
        keyboard.press("Enter")
        self.expect(status).to_contain_text("Open")
        self.expect(status).to_be_focused()
        count = Order.objects.filter(status="open").count()
        self.expect(page.locator("#list-status")).to_have_text(f"{count} orders")
        filtered = page.url

        order = Order.objects.filter(status="open").order_by("-ordered", "-pk")[0]
        self.tab_to(page.get_by_role("link", name=str(order), exact=True))
        keyboard.press("Enter")
        self.expect(self.heading(str(order))).to_be_visible()

        # The first line, from left to right, with a mistake in it.
        handle = page.locator(".br-handle").first
        self.tab_to(handle)
        for name in ["product", "unit_price", "quantity"]:
            keyboard.press("Tab")
            self.expect(page.locator(f"#id_lines-0-{name}")).to_be_focused()
            self.assert_seen()
        quantity = self.box("lines-0-quantity")
        keyboard.type("0")
        self.tab_to(self.button("Save"))
        keyboard.press("Enter")
        mistake = page.get_by_role("link", name="Order lines 1: Quantity")
        self.expect(mistake).to_be_focused()
        self.assert_seen()
        keyboard.press("Enter")
        self.expect(quantity).to_be_focused()
        self.expect(quantity).to_have_value("0")
        self.expect(quantity).to_have_attribute("aria-invalid", "true")
        self.assertIn("greater than or equal to 1", self.described(quantity))

        # What was wrong is selected, so typing replaces it.
        keyboard.type("7")
        self.tab_to(self.button("Save"))
        keyboard.press("Enter")
        self.expect(page.locator(".br-message-success")).to_be_visible()
        self.expect(page).to_have_url(filtered)
        with self.lock:
            line = order.lines.order_by("position", "pk")[0]
            self.assertEqual(line.quantity, 7)
            self.assertEqual(LogEntry.objects.count(), 1)
        # The next page starts at its top, as after any other link.
        keyboard.press("Tab")
        self.expect(
            page.get_by_role("link", name="Skip to main content")
        ).to_be_focused()

    def test_escape_closes_one_thing_at_a_time(self):
        page, keyboard = self.page, self.keyboard
        page.set_viewport_size(PHONE)
        page.goto("/admin/shop/order/")
        menu, search = self.button("Menu"), page.locator(".br-search")
        self.tab_to(menu)
        keyboard.press("Enter")
        self.expect(menu).to_have_attribute("aria-expanded", "true")
        self.tab_to(search)
        keyboard.press("Enter")
        box = page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()
        self.assert_focus_stays_in_front()
        box.focus()
        keyboard.press("Escape")
        self.expect(box).to_be_hidden()
        self.expect(menu).to_have_attribute("aria-expanded", "true")
        self.expect(search).to_be_focused()
        keyboard.press("Escape")
        self.expect(menu).to_have_attribute("aria-expanded", "false")
        self.expect(menu).to_be_focused()
        self.assert_seen()

    def assert_focus_stays_in_front(self):
        """Tab may leave for the browser's own buttons, and never for the page behind."""
        for key in ["Tab", "Shift+Tab"]:
            for _ in range(6):
                self.keyboard.press(key)
                self.assertFalse(self.page.evaluate(BEHIND_THE_DIALOG), key)

    def test_a_popup_keeps_the_focus_and_gives_it_back(self):
        self.open_order()
        page = self.page
        opener = page.get_by_role("link", name="Add another customer")
        opener.focus()
        self.keyboard.press("Enter")
        dialog = page.get_by_role("dialog", name="Add customer")
        self.expect(dialog).to_be_visible()
        company = page.frame_locator("dialog iframe").get_by_label("Company")
        self.expect(company).to_be_focused()
        self.assert_focus_stays_in_front()
        company.focus()
        self.keyboard.press("Escape")
        self.expect(dialog).to_be_hidden()
        self.expect(opener).to_be_focused()

    def test_a_popup_has_a_name_before_its_page_is_there(self):
        self.open_order()
        held = Held(self.page, "**/customer/add/**", "_popup")
        self.page.get_by_role("link", name="Add another customer").click()
        held.wait_for_request()
        dialog = self.page.locator("dialog.br-dialog")
        self.expect(dialog).to_have_accessible_name("Add another customer")
        frame = dialog.locator("iframe")
        self.expect(frame).to_have_attribute("title", "Add another customer")
        held.let_go()
        self.expect(dialog).to_have_accessible_name("Add customer")
        self.expect(frame).to_have_attribute("title", "Add customer")

    def test_what_a_lookup_says_while_it_waits(self):
        order = self.open_order()
        page, keyboard = self.page, self.keyboard
        box = page.get_by_role("combobox", name="Customer")
        held = Held(page, "**/autocomplete/**", "term=")
        box.focus()
        keyboard.press("ControlOrMeta+a")
        keyboard.type("e")
        held.wait_for_request()
        self.expect(box).to_have_attribute("aria-expanded", "false")
        held.let_go()
        options = page.locator("#id_customer_options [role=option]")
        found = Customer.objects.filter(company__icontains="e")
        self.assertGreater(options.count(), 2)
        self.expect(box).to_have_attribute("aria-expanded", "true")
        self.assertIsNone(box.get_attribute("aria-activedescendant"))
        for index in range(2):
            keyboard.press("ArrowDown")
            option = options.nth(index)
            self.expect(option).to_have_attribute("aria-selected", "true")
            self.expect(box).to_have_attribute(
                "aria-activedescendant", option.get_attribute("id")
            )
            self.expect(box).to_be_focused()
            selected = page.locator("#id_customer_options [aria-selected=true]")
            self.expect(selected).to_have_count(1)
        name = options.nth(1).text_content()
        keyboard.press("Enter")
        self.expect(box).to_have_value(name)
        self.expect(box).to_have_attribute("aria-expanded", "false")
        self.assertIsNone(box.get_attribute("aria-activedescendant"))
        with page.expect_request(lambda request: request.method == "POST") as sent:
            self.button("Save and continue editing").click()
        self.expect(page.get_by_text("changed successfully")).to_be_visible()
        with self.lock:
            chosen = found.get(company=name)
            order.refresh_from_db()
        self.assertEqual(parse_qs(sent.value.post_data)["customer"], [str(chosen.pk)])
        self.assertEqual(order.customer, chosen)

    def test_a_lookup_with_a_mistake_says_so(self):
        self.open_order()
        page = self.page
        self.button("Add order line").click()
        page.locator(".br-inline tbody tr").last.locator("[name$=unit_price]").fill("5")
        self.save_with_mistakes()
        # Sent back by the server.
        row = page.locator(".br-inline tbody tr").last
        product = row.get_by_role("combobox")
        self.expect(product).to_have_attribute("aria-invalid", "true")
        self.assertEqual(self.described(product), "This field is required.")
        # Noticed by the script.
        product.fill("no such thing")
        self.expect(row.get_by_text("No results found")).to_be_visible()
        self.keyboard.press("Tab")
        self.expect(row.get_by_text("Choose one from the list")).to_be_visible()
        self.expect(product).to_have_attribute("aria-invalid", "true")
        self.assertIn("Choose one from the list", self.described(product))
        # What the server said stays until it's sent again, as for any other box.
        product.fill("Tinned sardines")  # Its whole name, so there's nothing to pick.
        self.expect(row.get_by_text("Choose one from the list")).to_be_hidden()
        self.expect(product).to_have_value("Tinned sardines")
        self.expect(product).to_have_attribute("aria-invalid", "true")
        self.assertEqual(self.described(product), "This field is required.")

    def test_a_lookup_is_fine_again_after_a_choice(self):
        self.open_order()
        page = self.page
        customer = page.get_by_role("combobox", name="Customer")
        customer.fill("no such thing")
        self.expect(page.get_by_text("No results found")).to_be_visible()
        self.keyboard.press("Tab")
        self.expect(customer).to_have_attribute("aria-invalid", "true")
        self.assertIn("Choose one from the list", self.described(customer))
        customer.fill("Bistro")
        page.locator("[role=option]", has_text="Bistro Lumen").click()
        self.expect(customer).to_have_value("Bistro Lumen")
        self.assertIsNone(customer.get_attribute("aria-invalid"))
        self.assertEqual(self.described(customer), "")

    def test_rows_that_come_and_go(self):
        order = Order.objects.filter(status="open").latest("pk")
        order.lines.all().delete()
        OrderLine.objects.create(
            order=order, product=Product.objects.get(name="Ajvar"), unit_price=1
        )
        self.open_order()
        page = self.page
        add = self.button("Add order line")
        for price in ["wrong", "2.50", "worse"]:
            add.focus()
            self.keyboard.press("Enter")
            row = page.locator(".br-inline tbody tr").last
            self.expect(row.get_by_role("combobox", name="Product")).to_be_focused()
            row.get_by_label("Unit price").fill(price)
        self.assertEqual(page.evaluate(REPEATED_IDS), [])
        self.assertEqual(page.evaluate(LOOSE_ENDS), [])
        self.save_with_mistakes()
        self.assertEqual(page.evaluate(LOOSE_ENDS), [])
        for index, price in enumerate(["1.00", "wrong", "2.50", "worse"]):
            self.expect(self.box(f"lines-{index}-unit_price")).to_have_value(price)

        remove = page.get_by_role("button", name="Remove").first
        remove.focus()
        self.keyboard.press("Enter")
        self.expect(add).to_be_focused()
        self.assert_seen()
        status = page.locator("#lines-group [role=status][data-removed]")
        self.expect(status).to_have_text("Removed wrong")
        self.assertEqual(page.evaluate(REPEATED_IDS), [])
        self.assertEqual(page.evaluate(LOOSE_ENDS), [])
        # Each mistake still belongs to its box, and none to the row that's gone.
        price = self.box("lines-2-unit_price")
        self.expect(price).to_have_value("worse")
        self.expect(price).to_have_attribute("aria-invalid", "true")
        self.assertIn("Enter a number", self.described(price))
        links = page.locator("form [role=alert] a")
        self.expect(links).to_have_text(
            [
                "Order lines 3: Product",
                "Order lines 4: Product",
                "Order lines 4: Unit price",
            ]
        )
        for link, name in zip(
            links.all(), ["1-product", "2-product", "2-unit_price"], strict=True
        ):
            link.focus()
            self.keyboard.press("Enter")
            self.expect(page.locator(f"#id_lines-{name}")).to_be_focused()

    def test_every_reference_leads_somewhere(self):
        for model in ["auth/user", "shop/product", "shop/supplier", "shop/category"]:
            for part in ["", "add/"]:
                with self.subTest(model=model, part=part):
                    self.page.goto(f"/admin/{model}/{part}")
                    self.assertEqual(self.page.evaluate(REPEATED_IDS), [])
                    self.assertEqual(self.page.evaluate(LOOSE_ENDS), [])

    def test_zoomed_in(self):
        """Nothing is wider than the window, and each stop can be seen."""
        page = self.page
        page.set_viewport_size(ZOOMED)
        for address in ["/admin/", "/admin/shop/order/"]:
            page.goto(address)
            self.assert_fits(address)
        self.open_order()
        self.assert_fits("the order")
        self.box("lines-0-quantity").fill("0")
        self.save_with_mistakes()
        self.assert_fits("its mistakes")
        self.expect(page.locator("form [role=alert] a").first).to_be_focused()
        self.tab_to(self.button("Save"))

    def test_ticked_rows_when_zoomed_in(self):
        """All of the bar is in sight, and it leaves room for the rows."""
        page = self.page
        bar = page.locator(".br-selection-bar")
        action, run = bar.get_by_label("Action"), bar.get_by_role("button", name="Run")
        clear = bar.get_by_role("button", name="Clear selection")
        for size in [ZOOMED, {"width": 481, "height": 320}]:
            page.set_viewport_size(size)
            page.goto("/admin/shop/product/")
            for box in ["Select Ajvar", "Select all on this page"]:
                with self.subTest(size=size, box=box):
                    page.get_by_role("checkbox", name=box).check()
                    for part in [bar.get_by_role("status"), action, run, clear]:
                        self.expect(part).to_be_in_viewport(ratio=1)
                    height = bar.bounding_box()["height"]
                    self.assertLessEqual(height, size["height"] / 2)
        action.select_option("publish")
        run.click()
        self.expect(page.get_by_text(re.compile(r"^\d+ published\.$"))).to_be_visible()

    def assert_fits(self, what):
        wide = "document.documentElement.scrollWidth - innerWidth"
        self.assertLessEqual(self.page.evaluate(wide), 0, what)
