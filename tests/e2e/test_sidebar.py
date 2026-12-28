"""The sidebar, wide and folded to a strip of icons."""

from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import override_settings

from ..test_overrides import own_templates
from .browser import BrowserTestCase

SMALL = {"width": 779, "height": 535}
WIDE = {"width": 1280, "height": 720}
PHONE = {"width": 390, "height": 800}
ADDS = """{% extends "backroom/base.html" %}
{% block sidebar %}{{ block.super }}<p>Extension 204</p>{% endblock %}"""
REPLACES = """{% extends "backroom/base.html" %}
{% block sidebar %}<p>All our own</p>{% endblock %}"""


class SidebarTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        # Logging in loads a whole page, and its buttons do nothing before the scripts.
        self.page.wait_for_load_state()
        self.sidebar = self.page.locator(".br-sidebar")
        self.fold = self.page.get_by_role("button", name="Toggle navigation")
        self.nav = self.page.get_by_role("navigation", name="Main")

    def assert_folded(self, is_folded):
        self.expect(self.fold).to_have_attribute(
            "aria-expanded", "false" if is_folded else "true"
        )
        self.expect(self.sidebar).to_have_css("width", "56px" if is_folded else "240px")

    def link(self, name):
        return self.nav.get_by_role("link", name=name, exact=True)

    def test_a_colour_of_its_own_in_both_themes(self):
        look = {**settings.BACKROOM, "ACCENT": "#7a2e3b", "SIDEBAR_COLOR": "#302161"}
        with self.settings(BACKROOM=look):
            self.page.goto("/admin/shop/order/")
            choice = self.page.get_by_label("Theme")
            choice.select_option("light")
            # Dark enough already, so it's used as it is.
            self.expect(self.sidebar).to_have_css("background-color", "rgb(48, 33, 97)")
            self.expect(self.sidebar).to_have_css("color", "rgb(230, 234, 235)")
            page_text = self.page.locator("h1").evaluate(
                "e => getComputedStyle(e).color"
            )
            self.assertNotEqual(page_text, "rgb(230, 234, 235)")
            choice.select_option("dark")
            self.expect(self.sidebar).to_have_css("background-color", "rgb(33, 28, 58)")

    def test_with_the_keyboard(self):
        self.assert_folded(False)
        self.fold.press("Enter")
        self.assert_folded(True)
        self.expect(self.fold).to_be_focused()
        self.fold.press("Space")
        self.assert_folded(False)
        self.expect(self.fold).to_be_focused()

    def test_tab_goes_down_the_strip_and_names_each_icon(self):
        self.fold.click()
        links = self.nav.get_by_role("link")
        self.page.get_by_role("link", name="Harbour Wholesale").focus()
        self.page.keyboard.press("Tab")
        self.expect(self.fold).to_be_focused()
        self.page.keyboard.press("Tab")
        self.expect(self.sidebar.get_by_role("button", name="Search")).to_be_focused()
        last = 0
        self.assertGreater(links.count(), 5)
        for link in links.all():
            self.page.keyboard.press("Tab")
            self.expect(link).to_be_focused()
            box = link.bounding_box()
            self.assertGreater(box["y"], last)
            last = box["y"]
            self.assert_named_beside(link)
        # What is out of sight is left out here too.
        self.page.keyboard.press("Tab")
        self.assertFalse(
            self.page.evaluate("!!document.activeElement.closest('.br-sidebar')")
        )

    def assert_named_beside(self, link, on_the_left=False):
        name = link.locator(".br-rail-name")
        self.expect(name).to_be_in_viewport(ratio=1)
        icon, box = link.locator("svg").bounding_box(), name.bounding_box()
        self.assertGreater(box["width"], 20)
        # In one line with its icon, and not on top of it.
        middles = [part["y"] + part["height"] / 2 for part in (icon, box)]
        self.assertAlmostEqual(*middles, delta=3)
        left, right = (box, icon) if on_the_left else (icon, box)
        self.assertLess(left["x"] + left["width"], right["x"])
        # Nothing of the page covers it.
        self.assertTrue(
            name.evaluate(
                """el => {
                  const box = el.getBoundingClientRect();
                  const x = box.left + box.width / 2, y = box.top + box.height / 2;
                  return el.contains(document.elementFromPoint(x, y));
                }"""
            )
        )

    def test_the_mouse_shows_a_name(self):
        self.page.goto("/admin/shop/order/")
        self.fold.click()
        tags = self.link("Tags")
        self.assertLess(tags.locator(".br-rail-name").bounding_box()["width"], 2)
        tags.hover()
        self.assert_named_beside(tags)
        tags.click()
        self.expect(self.heading("Tags")).to_be_visible()
        self.expect(self.link("Tags")).to_have_attribute("aria-current", "page")

    def test_names_on_the_left_from_right_to_left(self):
        with override_settings(LANGUAGE_CODE="he"):
            self.page.goto("/admin/shop/order/")
            self.expect(self.page.locator("html")).to_have_attribute("dir", "rtl")
            self.page.locator(".br-fold").click()
            links = self.sidebar.locator("nav a")
            links.nth(1).hover()
            self.assert_named_beside(links.nth(1), on_the_left=True)

    def test_it_stays_as_chosen(self):
        self.fold.click()
        self.link("Tags").click()
        self.expect(self.heading("Tags")).to_be_visible()
        self.assert_folded(True)
        self.page.reload()
        self.assert_folded(True)
        self.page.go_back()
        self.expect(self.heading("Tags")).to_have_count(0)
        self.assert_folded(True)
        self.fold.click()
        self.page.reload()
        self.assert_folded(False)

    def test_the_window_decides_until_someone_does(self):
        self.page.set_viewport_size(SMALL)
        self.assert_folded(True)
        self.page.reload()
        self.assert_folded(True)
        self.page.set_viewport_size({**SMALL, "width": 1023})
        self.assert_folded(True)
        self.page.set_viewport_size({**SMALL, "width": 1024})
        self.assert_folded(False)
        self.page.set_viewport_size(SMALL)
        self.fold.click()
        self.assert_folded(False)
        self.page.set_viewport_size(WIDE)
        self.fold.click()
        self.page.set_viewport_size(SMALL)
        self.fold.click()
        self.page.reload()
        self.assert_folded(False)

    def test_a_status_is_readable_in_a_small_window(self):
        self.page.set_viewport_size(SMALL)
        self.page.goto("/admin/shop/order/")
        status = self.page.locator("#result_list .br-label").first.bounding_box()
        button = self.page.get_by_role("button", name="Mark as shipped").first
        self.assertLess(status["x"] + status["width"], button.bounding_box()["x"])

    def test_it_is_narrow_from_the_start(self):
        """The page doesn't jump once the scripts that wait for it have run."""
        self.fold.click()
        self.page.route("**/backroom/app.js*", lambda route: route.abort())
        self.page.reload()
        self.expect(self.sidebar).to_have_css("width", "56px")
        # The other scripts miss the one that was held back.
        self.problems.clear()

    def test_without_storage(self):
        self.page.add_init_script(
            """Object.defineProperty(window, "localStorage", {
              get() { throw new DOMException("blocked", "SecurityError"); },
            });"""
        )
        self.page.reload()
        self.assert_folded(False)
        self.fold.click()
        self.assert_folded(True)
        self.link("Tags").click()
        self.expect(self.heading("Tags")).to_be_visible()
        self.assert_folded(True)

    def test_folding_ends_a_search_for_a_page(self):
        find = self.page.get_by_role("searchbox", name="Find a page")
        find.fill("supp")
        self.expect(self.link("Tags")).to_be_hidden()
        self.fold.click()
        self.expect(find).to_be_hidden()
        self.expect(self.link("Tags")).to_be_visible()
        self.fold.click()
        self.expect(find).to_have_value("")

    def test_the_search_for_everything_opens_from_the_strip(self):
        self.fold.click()
        self.sidebar.get_by_role("button", name="Search").click()
        box = self.page.get_by_role("combobox", name="Search pages and records")
        self.expect(box).to_be_focused()

    def test_the_account_is_back_when_it_opens(self):
        log_out = self.page.get_by_role("button", name="Log out")
        self.fold.click()
        self.expect(log_out).to_be_hidden()
        self.expect(self.page.get_by_label("Theme")).to_be_hidden()
        self.fold.click()
        self.expect(log_out).to_be_visible()
        self.expect(self.page.get_by_label("Theme")).to_be_visible()

    def test_the_strip_scrolls_to_the_current_page(self):
        self.fold.click()
        self.page.set_viewport_size({"width": 1280, "height": 260})
        self.page.goto("/admin/auth/group/")
        self.expect(self.link("Groups")).to_be_in_viewport(ratio=1)

    def test_a_phone_has_its_menu_whatever_was_chosen(self):
        self.fold.click()
        self.page.set_viewport_size(PHONE)
        self.expect(self.fold).to_have_count(0)
        self.expect(self.nav).to_have_count(0)
        self.page.get_by_role("button", name="Menu").click()
        name = self.link("Tags").locator(".br-rail-name")
        self.assertGreater(name.bounding_box()["width"], 20)
        self.expect(self.page.get_by_role("button", name="Log out")).to_be_visible()
        self.expect(self.page.get_by_label("Theme")).to_be_visible()

    def test_what_a_project_adds_waits_until_it_opens(self):
        with own_templates({"backroom/base.html": ADDS}):
            self.page.reload()
            added = self.page.get_by_text("Extension 204")
            self.expect(added).to_be_visible()
            self.fold.click()
            self.expect(added).to_be_hidden()
            self.fold.click()
            self.expect(added).to_be_visible()

    def test_a_sidebar_of_a_projects_own_is_never_narrow(self):
        """It has no button to open it again."""
        self.fold.click()
        with own_templates({"backroom/base.html": REPLACES}):
            self.page.reload()
            self.expect(self.page.get_by_text("All our own")).to_be_visible()
            self.expect(self.fold).to_have_count(0)
            self.expect(self.sidebar).to_have_css("width", "240px")

    def test_a_page_without_a_menu_keeps_its_width(self):
        self.fold.click()
        with override_settings(BACKROOM={"SIDEBAR": f"{__name__}.no_menu"}):
            self.page.reload()
            self.expect(self.sidebar).to_have_count(0)
            self.assertEqual(self.page.locator("#main").bounding_box()["width"], 1280)


def no_menu(request):
    return False
