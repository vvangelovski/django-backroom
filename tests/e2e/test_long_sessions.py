"""
One page that stays open all day. Turbo exchanges what's in it, so whatever a page leaves
behind stays until the window is closed.

COUNTERS counts what's still active, from before the first script of a page. It keeps nothing
alive that it counts. E2E_CYCLES=50, as "tox -e long" sets it, goes round more often and
measures on the way. No limit on memory or time: only numbers that grow are a fault.
"""

import json
import os
from io import StringIO
from pathlib import Path
from unittest import mock, skipUnless

from django.contrib.admin.models import LogEntry
from django.core.management import call_command
from django.test import tag
from shop.models import Order

from backroom import hints

from .browser import BrowserTestCase
from .test_held_answers import Held

COUNTERS = """
(() => {
  if (window.top !== window) return;
  const active = { listeners: {}, intervals: 0, observers: 0, streams: 0, asking: 0 };
  window.active = active;
  window.happened = { visits: 0, loads: 0, submits: 0, changes: 0, dialogs: 0, streams: 0 };

  // Listeners of the window and the document. Those of an element go when it does.
  const { addEventListener: add, removeEventListener: remove } = EventTarget.prototype;
  const known = new WeakMap();
  const nameOf = (target) =>
    (target ?? window) === window ? "window" : target === document ? "document" : "";
  const isCapture = (options) => Boolean(typeof options === "object" ? options?.capture : options);
  const forget = (key, name, listener) => {
    if (known.get(listener)?.delete(key)) active.listeners[name] -= 1;
  };
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    const place = nameOf(this);
    if (place && listener && !options?.signal?.aborted) {
      const [name, key] = [`${place} ${type}`, `${place} ${type} ${isCapture(options)}`];
      if (!known.has(listener)) known.set(listener, new Set());
      if (!known.get(listener).has(key)) {
        known.get(listener).add(key);
        active.listeners[name] = (active.listeners[name] ?? 0) + 1;
        const end = () => forget(key, name, listener);
        const once = { once: true, capture: isCapture(options) };
        if (options?.once) add.call(this ?? window, type, end, once);
        if (options?.signal) add.call(options.signal, "abort", end, { once: true });
      }
    }
    return add.call(this ?? window, type, listener, options);
  };
  EventTarget.prototype.removeEventListener = function (type, listener, options) {
    const place = nameOf(this);
    if (place && listener) {
      forget(`${place} ${type} ${isCapture(options)}`, `${place} ${type}`, listener);
    }
    return remove.call(this ?? window, type, listener, options);
  };

  const { setInterval: start, clearInterval: stop, fetch } = window;
  const intervals = new Set();
  window.setInterval = (...args) => {
    const id = start(...args);
    intervals.add(id);
    active.intervals = intervals.size;
    return id;
  };
  window.clearInterval = (id) => {
    stop(id);
    intervals.delete(id);
    active.intervals = intervals.size;
  };
  window.fetch = async (...args) => {
    active.asking += 1;
    try {
      return await fetch(...args);
    } finally {
      active.asking -= 1;
    }
  };

  for (const name of ["MutationObserver", "ResizeObserver", "IntersectionObserver"]) {
    window[name] = class extends window[name] {
      #isOn = false;
      observe(...args) {
        if (!this.#isOn) active.observers += 1;
        this.#isOn = true;
        super.observe(...args);
      }
      disconnect() {
        if (this.#isOn) active.observers -= 1;
        this.#isOn = false;
        super.disconnect();
      }
    };
  }
  window.EventSource = class extends EventSource {
    #isOn = true;
    constructor(...args) {
      super(...args);
      active.streams += 1;
      window.happened.streams += 1;
    }
    close() {
      if (this.#isOn) active.streams -= 1;
      this.#isOn = false;
      super.close();
    }
  };

  const { showModal } = HTMLDialogElement.prototype;
  HTMLDialogElement.prototype.showModal = function () {
    window.happened.dialogs += 1;
    return showModal.call(this);
  };
  for (const [name, type] of [
    ["visits", "turbo:visit"],
    ["loads", "turbo:load"],
    ["submits", "turbo:submit-start"],
    ["changes", "change"],
  ]) {
    add.call(document, type, () => (window.happened[name] += 1));
  }
})();
"""
# A page that has nothing left to do.
IS_AT_REST = """() => active.asking === 0 && active.intervals === 0
  && !document.querySelector("[aria-busy=true], .turbo-progress-bar, [data-turbo-preview]")
  && document.readyState === "complete" """
# What's there of everything. The same after each cycle.
MEASURE = """() => ({
  ...active.listeners,
  intervals: active.intervals,
  observers: active.observers,
  streams: active.streams,
  controllers: window.Backroom.application.controllers.length,
  // Elements that Stimulus holds on to, because an action of theirs listens.
  bound: window.Backroom.application.dispatcher.eventListenerMaps.size,
  dialogs: document.querySelectorAll("dialog").length,
  open: document.querySelectorAll("dialog[open], [popover]:popover-open").length,
  frames: document.querySelectorAll("iframe").length,
  elements: document.querySelectorAll("*").length,
})"""
CYCLES = int(os.environ.get("E2E_CYCLES") or 0)
WARM_UP = 5


class SessionTestCase(BrowserTestCase):
    is_live = True

    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        self.order = Order.objects.filter(status="open").latest("pk")
        self.sent, self.questions = [], []
        self.page.on("request", self.note_request)
        self.page.on("dialog", self.answer)
        self.page.goto("/admin/shop/order/")
        # Gone as soon as the browser loads a page as a whole.
        self.page.evaluate("window.isTheSame = true")

    def tearDown(self):
        # To a page that asks nothing, and only then away. A question that's still on its way
        # would find the database being emptied.
        self.page.evaluate("Turbo.visit('/admin/password_change/')")
        self.expect(self.page.locator("[name=old_password]")).to_be_visible()
        self.at_rest()
        self.page.goto("about:blank")
        super().tearDown()

    def prepare(self, context):
        context.add_init_script(COUNTERS)

    def note_request(self, request):
        path = request.url.removeprefix(self.live_server_url).split("?")[0]
        if not path.startswith(("/static/", "/media/")) and "/live/" not in path:
            self.sent.append(f"{request.method} {path}")

    def answer(self, dialog):
        self.questions.append(dialog.type)
        dialog.accept()

    def at_rest(self):
        self.page.wait_for_function(IS_AT_REST)
        self.assertTrue(self.page.evaluate("window.isTheSame === true"))

    def box(self, name):
        return self.page.locator(f"[name={name}]")

    def button(self, name):
        return self.page.get_by_role("button", name=name, exact=True)

    def open_order(self):
        name = str(self.order)
        self.page.locator("#list").get_by_role("link", name=name, exact=True).click()
        self.expect(self.heading(name)).to_be_visible()

    def go_to_list(self):
        self.page.locator(".br-sidebar").get_by_role(
            "link", name="Orders", exact=True
        ).click()
        self.expect(self.heading("Orders")).to_be_visible()

    def cycle(self):
        page = self.page
        self.open_order()
        self.at_rest()
        customer = page.get_by_role("combobox", name="Customer")
        name = customer.input_value()
        customer.fill("Bistro")
        self.expect(
            page.locator("[role=option]", has_text="Bistro Lumen")
        ).to_be_visible()
        customer.press("Escape")
        customer.fill(name)
        self.expect(page.locator("[role=option]", has_text=name).first).to_be_visible()
        customer.press("Escape")
        page.get_by_role("link", name="Add another customer").click()
        company = page.frame_locator("dialog iframe").get_by_label("Company")
        self.expect(company).to_be_focused()
        page.keyboard.press("Escape")
        self.expect(page.locator("dialog.br-dialog")).to_have_count(0)

        rows = page.locator(".br-inline tbody tr")
        count = rows.count()
        self.button("Add order line").click()
        self.expect(rows).to_have_count(count + 1)
        rows.last.get_by_role("button", name="Remove").click()
        self.expect(rows).to_have_count(count)

        self.box("lines-0-quantity").fill("0")
        self.button("Save").click()
        self.expect(page.get_by_text("Nothing was saved yet")).to_be_visible()
        self.at_rest()
        self.go_to_list()
        self.at_rest()
        page.go_back()
        self.expect(self.heading(str(self.order))).to_be_visible()
        self.at_rest()
        page.go_forward()
        self.expect(self.heading("Orders")).to_be_visible()
        self.at_rest()

    def one_cycle(self):
        """What it asked of the server and of the person, and what happened in the page."""
        self.sent.clear()
        self.questions.clear()
        before = self.page.evaluate("({ ...happened })")
        self.cycle()
        after = self.page.evaluate("({ ...happened })")
        counted = {name: after[name] - before[name] for name in after}
        return {**counted, "sent": sorted(self.sent), "asked": list(self.questions)}

    def save_once(self, quantity):
        """A single save from the list, and all that came of it."""
        with self.lock:
            logged = LogEntry.objects.count()
            before = list(self.order.lines.order_by("pk").values())
        place = "history.state?.turbo?.restorationIndex ?? 0"
        start = self.page.evaluate(place)
        self.open_order()
        self.box("lines-0-quantity").fill(str(quantity))
        self.sent.clear()
        self.button("Save").click()
        self.expect(self.page.locator(".br-message-success")).to_be_visible()
        self.at_rest()
        with self.lock:
            after = list(self.order.lines.order_by("pk").values())
            changed = [
                [name, new[name]]
                for old, new in zip(before, after, strict=True)
                for name in old
                if old[name] != new[name]
            ]
            logged = LogEntry.objects.count() - logged
        return {
            "writes": [line for line in self.sent if line.startswith("POST")],
            "changed": changed,
            "logged": logged,
            "steps": self.page.evaluate(place) - start,
        }

    def assert_steady(self, cycles, measured_at=()):
        """The same requests and the same numbers in every cycle, after a few to warm up."""
        for _ in range(WARM_UP):
            self.cycle()
        start = self.page.evaluate(MEASURE)
        first = self.one_cycle()
        report = {"cycle": first, "0": {**start, **self.memory()}}
        for number in range(1, cycles + 1):
            self.assertEqual(self.one_cycle(), first, f"cycle {number}")
            if number in measured_at:
                numbers = self.page.evaluate(MEASURE)
                report[str(number)] = {**numbers, **self.memory()}
                self.assertEqual(numbers, start, f"cycle {number}")
        self.assertEqual(self.page.evaluate(MEASURE), start)
        return report

    def memory(self):
        """For the report only. What Chromium still holds after clearing up."""
        if self.browser.browser_type.name != "chromium":
            return {}
        session = self.page.context.new_cdp_session(self.page)
        session.send("Performance.enable")
        session.send("HeapProfiler.collectGarbage")
        metrics = session.send("Performance.getMetrics")["metrics"]
        session.detach()
        wanted = {"Nodes", "Documents", "JSEventListeners", "JSHeapUsedSize"}
        return {m["name"]: m["value"] for m in metrics if m["name"] in wanted}


@tag("browsers")
class LongSessionTests(SessionTestCase):
    def test_a_few_times_around(self):
        fresh = self.save_once(7)
        address = f"/admin/shop/order/{self.order.pk}/change/"
        self.assertEqual(fresh["writes"], [f"POST {address}"])
        self.assertEqual([fresh["changed"], fresh["logged"]], [[["quantity", 7]], 1])
        first = self.assert_steady(3)["cycle"]
        self.assertEqual(first["sent"].count(f"POST {address}"), 1)
        self.assertEqual(first["dialogs"], 1)
        again = self.save_once(9)
        self.assertEqual(again, {**fresh, "changed": [["quantity", 9]]})

    def test_back_leaves_no_popup_behind(self):
        """The browser's own button works while a pop-up is open."""
        self.open_order()
        self.at_rest()
        self.go_to_list()
        self.at_rest()
        self.open_order()
        self.at_rest()
        before = self.page.evaluate(MEASURE)
        self.page.get_by_role("link", name="Add another customer").click()
        company = self.page.frame_locator("dialog iframe").get_by_label("Company")
        self.expect(company).to_be_focused()
        self.page.evaluate("history.back()")
        self.expect(self.heading("Orders")).to_be_visible()
        self.at_rest()
        self.expect(self.page.locator("dialog.br-dialog")).to_have_count(0)
        self.page.evaluate("history.forward()")
        self.expect(self.heading(str(self.order))).to_be_visible()
        self.at_rest()
        self.assertEqual(self.page.evaluate(MEASURE), before)

    def test_a_late_answer_for_a_row_that_is_gone(self):
        self.open_order()
        page = self.page
        rows = page.locator(".br-inline tbody tr")
        held = Held(page, "**/autocomplete/**", "term=Ajvar")
        self.button("Add order line").click()
        rows.last.get_by_role("combobox").fill("Ajvar")
        held.wait_for_request()
        rows.last.get_by_role("button", name="Remove").click()
        self.button("Add order line").click()
        product = rows.last.get_by_role("combobox")
        self.expect(product).to_be_focused()
        price = rows.last.get_by_label("Unit price")
        before = price.input_value()
        held.let_go()
        self.expect(product).to_have_value("")
        self.expect(product).to_have_attribute("aria-expanded", "false")
        self.assertEqual(price.input_value(), before)
        self.assertEqual(rows.last.locator("[name$=product]").input_value(), "")

    def test_a_late_answer_for_a_page_that_is_gone(self):
        page = self.page
        other = Order.objects.filter(status="open").exclude(pk=self.order.pk)[0]
        self.open_order()
        held = Held(page, "**/autocomplete/**", "term=Bistro")
        page.get_by_role("combobox", name="Customer").fill("Bistro")
        held.wait_for_request()
        # What Turbo does for a link, to the same boxes with the same names.
        page.evaluate(
            "(to) => Turbo.visit(to)", f"/admin/shop/order/{other.pk}/change/"
        )
        self.expect(self.heading(str(other))).to_be_visible()
        held.let_go()
        self.at_rest()
        customer = page.get_by_role("combobox", name="Customer")
        self.expect(customer).to_have_value(other.customer.company)
        self.expect(customer).to_have_attribute("aria-expanded", "false")
        self.expect(self.box("customer")).to_have_value(str(other.customer_id))

    def test_one_stream_at_a_time(self):
        """A page that comes and goes hears about changes once, also after an outage."""
        is_down = [False]

        def answer(route):
            if is_down[0]:
                return route.fulfill(status=503)
            # Ends right away, and the browser connects again after an hour.
            route.fulfill(
                content_type="text/event-stream",
                body="retry: 3600000\nevent: ready\ndata:\n\n",
            )

        page = self.page
        # Without PostgreSQL or Redis there's nothing to send through.
        sender = mock.patch.object(hints, "send")
        with sender, mock.patch.object(hints, "is_on", lambda: True):
            page.route("**/live/stream/**", answer)
            page.clock.install()
            page.goto("/admin/shop/order/")
            page.evaluate("window.isTheSame = true")
            self.at_rest()
            for _ in range(3):
                self.open_order()
                self.at_rest()
                self.assertEqual(page.evaluate("active.streams"), 1)
                self.go_to_list()
                self.at_rest()
                self.assertEqual(page.evaluate("active.streams"), 1)
            is_down[0] = True
            self.open_order()
            page.wait_for_function("active.streams === 0")
            # Once a minute until it's there again.
            opened = "happened.streams"
            for is_down[0], streams in [(True, 0), (True, 0), (False, 1)]:
                before = page.evaluate(opened)
                page.clock.run_for(61_000)
                page.wait_for_function(f"active.streams === {streams}")
                self.assertEqual(page.evaluate(opened), before + 1)
            # The next page has its own, and nobody tries again for this one.
            self.go_to_list()
            self.at_rest()
            before = page.evaluate(opened)
            page.clock.run_for(121_000)
            self.assertEqual(page.evaluate("active.streams"), 1)
            self.assertEqual(page.evaluate(opened), before)


@skipUnless(CYCLES, "Set E2E_CYCLES, such as 50.")
@tag("long")
class LongestSessionTests(SessionTestCase):
    """What to look at after a change to what a page keeps: numbers after 10, 25 and 50."""

    def test_many_times_around(self):
        fresh = self.save_once(7)
        points = {number for number in (10, 25, 50, 100, 200) if number < CYCLES}
        report = self.assert_steady(CYCLES, {*points, CYCLES})
        self.assertEqual(self.save_once(9), {**fresh, "changed": [["quantity", 9]]})
        if path := os.environ.get("E2E_LONG_REPORT"):
            Path(path).write_text(json.dumps(report, indent=1))
