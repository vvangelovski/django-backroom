"""
Answers that arrive late: after another letter, after another choice, or after someone gave
up. The browser holds them back, so nothing depends on how fast anything is.
"""

from io import StringIO
from urllib.parse import parse_qs

from django.core.management import call_command
from django.test import tag
from shop.models import Customer, Order

from .browser import BrowserTestCase

# Asking for a page comes well before the address changes.
COUNT_VISITS = """() => {
  window.visits = 0;
  document.addEventListener("turbo:visit", () => (window.visits += 1));
}"""


class Held:
    """Keeps the answers whose address has ``text`` in it, until they're let go."""

    def __init__(self, page, pattern, text):
        self.page, self.text = page, text
        self.routes, self.ended = [], []
        page.route(pattern, self.hold)
        for event in ("requestfinished", "requestfailed"):
            page.on(event, self.note)

    def hold(self, route):
        if self.text in route.request.url:
            self.routes.append(route)
        else:
            route.continue_()

    def note(self, request):
        if any(request is route.request for route in self.routes):
            self.ended.append(request)

    def wait_until(self, is_so):
        for _ in range(500):
            if is_so():
                return
            self.page.wait_for_timeout(10)  # Also lets Playwright tell what happened.
        raise AssertionError(f"{len(self.routes)} asked, {len(self.ended)} ended")

    def wait_for_request(self):
        self.wait_until(lambda: self.routes)

    def let_go(self):
        """Until the browser has the answers, or says that it no longer wants them."""
        for route in self.routes:
            if not any(route.request is request for request in self.ended):
                route.continue_()
        self.wait_until(lambda: len(self.ended) == len(self.routes))
        # The scripts read an answer in a few steps. They're through after this.
        self.page.evaluate("() => new Promise((done) => setTimeout(done, 100))")


@tag("browsers")
class HeldAnswerTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()

    # The search for everything

    def search(self, term):
        self.page.goto("/admin/")
        self.page.evaluate(COUNT_VISITS)
        held = Held(self.page, "**/search/?&term=*", f"term={term}&")
        self.page.keyboard.press("Control+k")
        box = self.page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()
        self.page.keyboard.type(term)
        held.wait_for_request()
        self.page.keyboard.press("Enter")
        return held, box

    def assert_still_here(self):
        self.assertEqual(self.page.evaluate("window.visits"), 0)
        self.expect(self.page).to_have_url(f"{self.live_server_url}/admin/")
        self.expect(self.heading("Ajvar")).to_have_count(0)

    def test_enter_waits_for_a_late_answer(self):
        held, _ = self.search("Ajvar")
        self.assert_still_here()
        held.let_go()
        self.expect(self.heading("Ajvar")).to_be_visible()

    def test_escape_takes_enter_back(self):
        held, box = self.search("Ajvar")
        self.page.keyboard.press("Escape")
        self.expect(box).to_be_hidden()
        held.let_go()
        self.assert_still_here()
        # It searches again when it's opened again, and Enter works as before.
        self.page.keyboard.press("Control+k")
        self.expect(box).to_have_value("Ajvar")
        self.page.keyboard.press("Enter")
        held.wait_until(lambda: len(held.routes) == 2)
        held.let_go()
        self.expect(self.heading("Ajvar")).to_be_visible()

    def test_click_outside_takes_enter_back(self):
        held, box = self.search("Ajvar")
        self.page.mouse.click(5, 5)
        self.expect(box).to_be_hidden()
        held.let_go()
        self.assert_still_here()

    # Looking up a related object

    def open_order(self):
        order = Order.objects.filter(status="open").exclude(
            customer__company__in=["Bistro Lumen", "Kantine Ost"]
        )[0]
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        box = self.page.get_by_role("combobox", name="Customer")
        self.expect(box).to_have_value(order.customer.company)
        return order, box

    def option(self, name):
        return self.page.get_by_role("option", name=name, exact=True)

    def assert_customer(self, order, name):
        """What the box shows, what the form would send, and what is stored after that."""
        customer = Customer.objects.get(company=name)
        self.expect(self.page.get_by_role("combobox", name="Customer")).to_have_value(
            name
        )
        with self.page.expect_request(lambda request: request.method == "POST") as sent:
            self.page.get_by_role("button", name="Save and continue editing").click()
        values = parse_qs(sent.value.post_data)
        self.assertEqual(values["customer"], [str(customer.pk)])
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.customer, customer)

    def test_late_answer_leaves_a_newer_choice(self):
        order, box = self.open_order()
        held = Held(self.page, "**/autocomplete/**", "term=Bistro")
        box.fill("Bistro")
        held.wait_for_request()
        box.fill("Kantine")
        self.option("Kantine Ost").click()
        self.expect(box).to_have_value("Kantine Ost")
        held.let_go()
        self.expect(self.option("Bistro Lumen")).to_be_hidden()
        self.assert_customer(order, "Kantine Ost")

    def test_late_answer_chooses_for_enter(self):
        order, box = self.open_order()
        held = Held(self.page, "**/autocomplete/**", "term=Bistro")
        box.fill("Bistro")
        held.wait_for_request()
        box.press("Enter")
        held.let_go()
        self.assert_customer(order, "Bistro Lumen")

    def test_escape_ends_a_lookup(self):
        order, box = self.open_order()
        name = order.customer.company
        held = Held(self.page, "**/autocomplete/**", "term=Bistro")
        box.fill("Bistro")
        held.wait_for_request()
        box.press("Enter")
        box.press("Escape")
        self.expect(box).to_have_value(name)
        held.let_go()
        self.expect(self.option("Bistro Lumen")).to_be_hidden()
        self.assert_customer(order, name)

    def test_escape_before_the_list_opens(self):
        """Nothing was typed: the arrow keys opened the list, and wait for it too."""
        order, box = self.open_order()
        name = order.customer.company
        held = Held(self.page, "**/autocomplete/**", "term=&")
        box.focus()
        for key in ["ArrowDown", "ArrowDown", "ArrowDown", "Enter"]:
            box.press(key)
        held.wait_for_request()
        box.press("Escape")
        held.let_go()
        self.expect(self.page.locator(".br-options:popover-open")).to_have_count(0)
        self.assert_customer(order, name)
