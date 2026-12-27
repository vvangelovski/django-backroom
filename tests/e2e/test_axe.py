"""
Looks for mistakes that a program can find, with axe-core. "npm ci" puts it in node_modules,
in the version that package.json names. It only ever gets into the browser of these tests.

What it finds is no proof that a page works for everyone, see docs/project/contributing.md.
With E2E_AXE_REPORT, a path, all that it found and couldn't decide goes there as JSON.
"""

import json
import os
from io import StringIO
from pathlib import Path
from unittest import skipUnless

from django.core.management import call_command
from django.test import tag
from shop.models import Order, Product

from .browser import BrowserTestCase

FOLDER = Path(__file__).resolve().parents[2] / "node_modules/axe-core"
PHONE = {"width": 390, "height": 844}
# What it can't decide by itself, and why that's fine. Anything else fails.
UNDECIDED = {
    "frame-tested": "The page in a pop-up is scanned by itself.",
    "label-content-name-mismatch": "The × of a button named “Close” isn't a word.",
}
RUN = """async (rules) => {
  const options = { resultTypes: ["violations", "incomplete"] };
  if (rules) options.runOnly = rules;
  const found = await axe.run(document, options);
  return Object.fromEntries(["violations", "incomplete"].map((kind) => [
    kind,
    found[kind].map(({ id, impact, nodes }) => ({
      rule: id,
      impact,
      elements: nodes.map(({ target, any, all, none }) => ({
        element: target.join(" "),
        reason: [...any, ...all, ...none].map(({ message }) => message).join("; "),
      })),
    })),
  ]));
}"""
# The shadows at the edges of a table and the arrow of a select are pictures, and axe
# doesn't look at colours in front of one.
PLAIN = "*, ::before, ::after { background-image: none !important }"
# Text over a chart, one sign alone, or beside something that floats: axe can't tell what's
# behind it. This takes the colours of what the text is in, which is right on these pages.
TOO_FAINT = """(selectors) => {
  const context = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true });
  const paint = (colours) => {
    context.clearRect(0, 0, 1, 1);
    for (const colour of colours) {
      context.fillStyle = colour;
      context.fillRect(0, 0, 1, 1);
    }
    return [...context.getImageData(0, 0, 1, 1).data].slice(0, 3);
  };
  const light = (colour) => {
    const [r, g, b] = colour.map((part) => part / 255).map(
      (part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4),
    );
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const found = [];
  for (const selector of selectors) {
    const element = document.querySelector(selector);
    const style = getComputedStyle(element);
    const behind = [];
    for (let box = element; box; box = box.parentElement) {
      behind.unshift(getComputedStyle(box).backgroundColor);
    }
    const isDrawn = element instanceof SVGElement;
    const text = paint([...behind, isDrawn ? style.fill : style.color]);
    const [more, less] = [light(text), light(paint(behind))].sort((a, b) => b - a);
    const size = parseFloat(style.fontSize);
    const isLarge = size >= 24 || (size >= 18.66 && style.fontWeight >= 700);
    const ratio = (more + 0.05) / (less + 0.05);
    if (ratio < (isLarge ? 3 : 4.5)) found.push(`${selector}: ${ratio.toFixed(2)}`);
  }
  return found;
}"""
SETTLED = """() => document.readyState === "complete"
  && !document.querySelector("turbo-frame[busy]")
  && [...document.images].every((image) => image.complete)"""


# With E2E_AXE set, as "tox -e axe" does, it has to be there.
@skipUnless(FOLDER.exists() or "E2E_AXE" in os.environ, "Run npm ci first.")
@tag("axe")
class AxeTests(BrowserTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = (FOLDER / "axe.min.js").read_text()
        cls.report = {}

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        if path := os.environ.get("E2E_AXE_REPORT"):
            version = json.loads((FOLDER / "package.json").read_text())["version"]
            report = {"axe-core": version, "states": cls.report}
            Path(path).write_text(json.dumps(report, indent=1, ensure_ascii=False))

    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        self.page.emulate_media(reduced_motion="reduce")

    def find(self, frame):
        frame.wait_for_function(SETTLED)
        frame.evaluate(self.script)
        self.assertTrue(frame.evaluate("'axe' in window"))
        found = frame.evaluate(RUN, None)
        style = frame.add_style_tag(content=PLAIN)
        colours = frame.evaluate(RUN, ["color-contrast"])
        style.evaluate("(element) => element.remove()")
        for kind in ("violations", "incomplete"):
            others = [one for one in found[kind] if one["rule"] != "color-contrast"]
            found[kind] = others + colours[kind]
        unsure = [
            element["element"]
            for one in colours["incomplete"]
            for element in one["elements"]
        ]
        found["too faint"] = frame.evaluate(TOO_FAINT, unsure)
        return found

    def scan(self, state, frame=None):
        self.report[state] = found = self.find(frame or self.page.main_frame)
        with self.subTest(state=state):
            self.assertEqual(found["violations"], [])
            self.assertEqual(found["too faint"], [])
            rules = {one["rule"] for one in found["incomplete"]} - {"color-contrast"}
            self.assertLessEqual(rules, set(UNDECIDED), found["incomplete"])

    def test_it_finds_mistakes(self):
        """Otherwise the rest would pass without looking."""
        self.page.evaluate(
            """() => document.querySelector("main").insertAdjacentHTML("beforeend", `
              <button id="nameless"></button>
              <p id="faint" style="color: #ccc; background: #fff">Hardly there</p>`)"""
        )
        found = self.find(self.page.main_frame)["violations"]
        self.assertEqual(
            {one["rule"] for one in found}, {"button-name", "color-contrast"}
        )
        self.assertEqual(
            self.page.evaluate(TOO_FAINT, ["#faint", "h1"]), ["#faint: 1.61"]
        )

    def test_logging_in(self):
        context = self.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        page.goto("/admin/")
        self.scan("login", page.main_frame)
        page.get_by_label("Username").fill("root")
        page.get_by_label("Password").fill("wrong")
        page.get_by_role("button", name="Log in").click()
        self.expect(page.locator(".errorlist")).to_be_visible()
        self.scan("login refused", page.main_frame)

    def test_light(self):
        self.look_around("light")

    def test_dark(self):
        self.look_around("dark")

    def test_phone(self):
        self.page.set_viewport_size(PHONE)
        self.page.goto("/admin/shop/order/")
        self.page.get_by_role("button", name="Menu").click()
        self.scan("phone, menu")
        self.open_invalid_order()
        self.scan("phone, form with mistakes")

    def look_around(self, scheme):
        page = self.page
        page.emulate_media(color_scheme=scheme)
        page.goto("/admin/")
        self.scan(f"{scheme}, home")
        product = Product.objects.get(name="Ajvar")
        page.goto(f"/admin/shop/product/{product.pk}/change/")
        for name in ["Description", "Selling"]:
            page.get_by_role("tab", name=name).click()
            self.scan(f"{scheme}, product, {name}")
        page.goto("/admin/shop/product/")
        self.expect(page.locator("#result_list")).to_be_visible()
        page.locator("#result_list tbody [type=checkbox]").first.check()
        self.scan(f"{scheme}, list with a ticked row")
        page.locator("summary", has_text="Category").click()
        self.scan(f"{scheme}, list with an open filter")

        self.open_invalid_order()
        self.scan(f"{scheme}, form with mistakes")
        page.get_by_role("combobox", name="Customer").click()
        self.expect(page.locator("#id_customer_options li").first).to_be_visible()
        page.keyboard.press("ArrowDown")
        self.scan(f"{scheme}, open lookup")
        page.keyboard.press("Escape")

        page.keyboard.press("Control+k")
        self.expect(page.locator("#palette-options li").first).to_be_visible()
        self.scan(f"{scheme}, search for everything")
        page.keyboard.press("Escape")

        page.get_by_role("link", name="Add another customer").click()
        popup = page.frame_locator("dialog iframe")
        self.expect(popup.get_by_role("heading", level=1)).to_be_visible()
        # Its page has been loaded by then.
        self.expect(page.get_by_role("dialog", name="Add customer")).to_be_visible()
        self.scan(f"{scheme}, around a pop-up")
        self.scan(f"{scheme}, inside a pop-up", page.frames[-1])

    def open_invalid_order(self):
        page = self.page
        order = Order.objects.filter(status="open").latest("pk")
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        page.locator("[name=lines-0-quantity]").fill("0")
        page.locator("[name=required]").fill("2001-01-01")
        page.get_by_role("button", name="Add order line").click()
        page.locator("[name$=unit_price]").last.fill("wrong")
        page.get_by_role("button", name="Save", exact=True).click()
        self.expect(page.get_by_text("Nothing was saved yet")).to_be_visible()
