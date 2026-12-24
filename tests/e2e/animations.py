"""
Takes the moving pictures in the documentation. Run with ``tox -e screenshots``. Each has a
still one beside it, whose name ends in ``-still``, for people who don't want things to move.
See ``docs/conf.py``.

The name of this file keeps it out of the usual test runs.
"""

from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from shop.models import Customer, Order, Product

from backroom import progress

from .. import records_who
from .camera import CameraTestCase
from .film import SCALE, Film
from .test_live import TwoPeople


class FilmTestCase(CameraTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        User.objects.filter(username="root").update(username="ben", first_name="Ben")
        self.page.set_viewport_size({"width": 1000, "height": 700})

    def new_context(self):
        return self.browser.new_context(
            base_url=self.live_server_url, device_scale_factor=SCALE
        )

    def part(self, page, top, height):
        """From a little above an element, as wide as the content of the page."""
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        main = page.locator("main").bounding_box()
        y = max(0, top.bounding_box()["y"] - 14)
        size = {"width": main["width"], "height": height}
        return page, {"x": main["x"], "y": y, **size}


class DeskAnimations(FilmTestCase):
    def setUp(self):
        self.lock = self.answer_one_at_a_time()
        delay = mock.patch("desk.courier.DELAY", 0)
        delay.start()
        self.addCleanup(delay.stop)
        super().setUp()
        self.order = Order.objects.earliest("pk")

    def open_order(self):
        self.page.goto(f"/admin/desk/deskorder/{self.order.pk}/change/")

    def scroll_to(self, name):
        heading = self.page.get_by_role("heading", name=name)
        heading.evaluate("e => scrollTo(0, scrollY + e.getBoundingClientRect().y - 60)")
        return heading

    def test_slow(self):
        page = self.page
        shipped = Order.objects.order_by("-ordered")[2]
        Order.objects.filter(pk=shipped.pk).update(
            status="shipped", shipped="2026-12-20"
        )
        page.goto("/admin/desk/deskorder/")
        _page, clip = self.part(page, page.locator("main h1"), 460)
        film = Film((page, {**clip, "y": 0}))
        film.wait(700)
        row = page.get_by_role("link", name=str(shipped))
        film.move(row)
        # The answer has to wait until there are pictures without it.
        held = []
        page.route("**/courier/", held.append)
        row.click()
        self.expect(page.locator("#courier")).to_contain_text("Asking")
        self.expect(page.locator("#customer-card")).to_contain_text("orders so far")
        film.wait(1700)
        held[0].continue_()
        self.expect(page.locator("#courier")).to_contain_text("On its way")
        film.wait(2500)
        film.save("turbo-slow")

    def test_picked(self):
        page = self.page
        self.open_order()
        film = Film(self.part(page, page.locator(".br-up"), 360))
        film.wait(1000)
        box = page.locator("#id_customer")
        film.click(box)
        box.fill("")
        film.type("bis")
        choice = page.get_by_role("option", name="Bistro Lumen")
        self.expect(choice).to_be_visible()
        film.wait(400)
        film.click(choice)
        self.expect(page.locator("#customer-card")).to_contain_text("Lyon")
        film.wait(2500)
        film.save("turbo-picked")

    def test_notes(self):
        page = self.page
        self.open_order()
        notes = page.locator("#notes")
        self.expect(notes).to_contain_text("No notes yet")
        film = Film(self.part(page, self.scroll_to("Notes"), 300))
        film.wait(800)
        for text in ("Ring twice", "Leave it at the back door"):
            film.click(notes.get_by_label("New note"))
            film.type(text)
            film.click(notes.get_by_role("button", name="Add note"))
            self.expect(notes.get_by_role("listitem").last).to_contain_text(text)
            film.wait(1000)
        film.wait(1500)
        film.save("turbo-notes")

    def test_cell(self):
        page = self.page
        page.goto("/admin/desk/deskorder/")
        film = Film(self.part(page, page.locator("thead"), 300))
        film.wait(800)
        cell = page.locator("td.field-quick_status").nth(2)
        film.click(cell.get_by_role("link"))
        self.expect(cell.get_by_role("combobox")).to_be_visible()
        film.wait(700)
        film.keep_still()
        film.move(cell.get_by_role("combobox"))
        cell.get_by_role("combobox").select_option("Cancelled")
        film.wait(600)
        film.click(cell.get_by_role("button", name="Save"))
        self.expect(cell).to_have_text("Cancelled")
        film.wait(2500)
        film.save("turbo-cell")

    def test_peek(self):
        page = self.page
        page.goto("/admin/desk/deskorder/")
        page.set_viewport_size({"width": 1000, "height": 480})
        film = Film(self.part(page, page.locator("main h1"), 460))
        film.wait(800)
        dialog = page.get_by_role("dialog", name="Quick look")
        for number in (1, 3):
            film.click(page.get_by_role("link", name="Peek").nth(number))
            self.expect(dialog).to_be_visible()
            film.wait(1500)
            film.keep_still()
            film.click(dialog.get_by_role("button", name="Close"))
            self.expect(dialog).to_be_hidden()
            film.wait(500)
        film.save("turbo-peek")

    def test_preview(self):
        page = self.page
        page.goto("/admin/desk/deskorder/raise-prices/")
        film = Film(self.part(page, page.locator("main h1"), 470))
        film.wait(700)
        percent = page.get_by_label("Raise by (%)")
        film.click(percent)
        new = page.locator("#preview tbody tr").first.locator("td").last
        old = Product.objects.order_by("name").first().unit_price
        for typed, factor in (("1", "1.01"), ("10", "1.10")):
            film.type(typed[-1])
            self.expect(new).to_have_text(f"{float(old) * float(factor):.2f}")
            film.wait(900)
        film.move(page.get_by_label("Category"))
        page.get_by_label("Category").select_option("Drinks")
        button = page.get_by_role("button", name="Change 4 prices")
        self.expect(button).to_be_visible()
        film.wait(1200)
        film.move(button)
        film.wait(1500)
        film.save("turbo-preview")

    def test_streams(self):
        page = self.page
        page.set_viewport_size({"width": 1000, "height": 1500})
        self.open_order()
        # The top of the page and the packing are far apart. Show both.
        title = page.locator(".br-up")
        _page, top = self.part(page, title, 120)
        heading = page.get_by_role("heading", name="Packing")
        film = Film(
            (page, top),
            self.part(page, heading, 200),
            names=["Top of the page", "Further down"],
        )
        count = page.locator("#packed-count")
        film.wait(1000)
        for number in range(1, 3):
            button = page.get_by_role("button", name="Pack", exact=True).first
            film.click(button, view=1)
            self.expect(count).to_have_text(f"{number} of 2 packed")
            film.wait(1100)
        film.keep_still()
        start_over = page.get_by_role("button", name="Start over")
        film.move(start_over, view=1)
        with page.expect_event("dialog") as asked:
            start_over.click(no_wait_after=True)
        asked.value.accept()
        self.expect(count).to_have_text("0 of 2 packed")
        film.wait(1500)
        film.save("turbo-streams")

    def test_board(self):
        page = self.page
        page.goto("/admin/desk/deskorder/board/")
        film = Film(self.part(page, page.locator("main h1"), 400))
        film.wait(800)
        shipped = page.locator("section[data-status=shipped]")
        for _again in range(2):
            card = page.locator("section[data-status=open] .desk-card").first
            name = card.get_by_role("link").inner_text()
            film.drag(card, shipped)
            self.expect(shipped).to_contain_text(name)
            film.wait(1300)
        film.wait(800)
        film.save("turbo-board")

    def test_tabs(self):
        page = self.page
        Customer.objects.update(contact="Mara Lind")
        # Tall enough that nothing has to scroll.
        page.set_viewport_size({"width": 1000, "height": 1700})
        self.open_order()
        about = page.locator("#about")
        about.scroll_into_view_if_needed()
        self.expect(about.get_by_role("listitem").first).to_be_visible()
        heading = page.get_by_role("heading", name="About the customer")
        film = Film(self.part(page, heading, 210))
        film.wait(1200)
        film.keep_still()
        film.click(about.get_by_role("link", name="Contact"))
        self.expect(about).to_contain_text("Mara Lind")
        film.wait(1500)
        film.click(about.get_by_role("link", name="Other orders"))
        self.expect(about.get_by_role("listitem").first).to_be_visible()
        film.wait(1200)
        film.save("turbo-tabs")

    def test_total(self):
        page = self.page
        self.open_order()
        page.set_viewport_size({"width": 1160, "height": 900})
        total = page.locator(".field-running_total").first
        film = Film(self.part(page, total, 235))
        film.wait(900)
        quantity = page.locator("[name=lines-0-quantity]")
        film.click(quantity)
        quantity.press("End")
        film.type("0")
        film.wait(1100)
        quantity.press("Backspace")
        film.wait(900)
        quantity.press("Backspace")
        film.wait(400)
        film.type("12")
        film.wait(1800)
        film.save("turbo-total")


class LiveAnimations(TwoPeople, FilmTestCase):
    """Ana does something, and Ben sees it."""

    def setUp(self):
        super().setUp()
        User.objects.filter(username="ana").update(first_name="Ana")
        self.theirs.set_viewport_size({"width": 1000, "height": 700})

    @records_who
    def test_form(self):
        product = Product.objects.get(name="Smoked trout")
        address = f"/admin/shop/product/{product.pk}/change/"
        self.page.goto(address)
        self.theirs.goto(address)
        news = self.page.locator("#object-news")
        self.expect(news).to_contain_text("Ana has this open")
        film = Film(
            self.part(self.theirs, self.theirs.locator(".br-up"), 175),
            self.part(self.page, self.page.locator(".br-up"), 175),
            names=["Ana", "Ben"],
        )
        film.wait(1500)
        name = self.theirs.get_by_label("Name", exact=True)
        film.click(name)
        name.press("End")
        film.type(" 200 g")
        self.expect(news).to_contain_text("Ana is editing this")
        film.wait(2000)
        film.keep_still()
        self.theirs.get_by_role("button", name="Save and continue").click()
        self.expect(self.theirs.get_by_text("changed successfully")).to_be_visible()
        self.expect(news).to_contain_text("Ana changed this")
        film.wait(2500)
        film.save("live-form-moving")

    def test_list(self):
        for page in (self.theirs, self.page):
            page.set_viewport_size({"width": 1160, "height": 700})
            page.goto("/admin/shop/order/")
        film = Film(
            self.part(self.theirs, self.theirs.locator("thead"), 215),
            self.part(self.page, self.page.locator("thead"), 215),
            names=["Ana", "Ben"],
        )
        film.wait(1200)
        order = Order.objects.filter(status="open").order_by("-ordered", "-pk")[1]
        button = self.theirs.locator(f"#row-{order.pk}").get_by_role(
            "button", name="Mark as shipped"
        )
        film.click(button)
        self.expect(self.theirs.locator(f"#row-{order.pk}")).to_contain_text("Shipped")
        # The message above the list moved it down.
        self.theirs.wait_for_load_state("networkidle")
        film.views = (
            self.part(self.theirs, self.theirs.locator("thead"), 215),
            film.views[1],
        )
        film.pointers[0] = None
        film.wait(900)
        self.look()
        self.expect(self.page.locator(f"#row-{order.pk}")).to_contain_text("Shipped")
        for _picture in range(12):
            film.wait(120)
        film.wait(2200)
        film.save("live-list-moving")

    def test_progress(self):
        page = self.page
        with mock.patch("shop.work.Thread") as thread:
            page.goto("/admin/shop/product/")
            page.locator("thead [type=checkbox]").check()
            page.get_by_label("Action").select_option("check")
            film = Film(self.part(page, page.locator("main h1"), 330))
            film.wait(700)
            film.click(page.get_by_role("button", name="Run"))
            self.expect(page.get_by_role("progressbar")).to_be_visible()
        film.pointers[0] = None
        names = Product.objects.order_by("name").values_list("name", flat=True)[:20]
        film.wait(700)
        job = None
        for number, name in enumerate(names, 1):
            with self.lock:
                job = job or progress.resume(thread.call_args[1]["args"][0])
                job.say(name)
                job.advance(1)
                job.write()
            if number % 4 == 0:
                self.expect(page.get_by_text(f"{number} of 20")).to_be_visible()
                film.wait(550)
                if number == 12:
                    film.keep_still()
        with self.lock:
            job.finish("20 of 20 have no description.")
        self.expect(page.get_by_text("have no description")).to_be_visible()
        film.wait(2500)
        film.save("progress-moving")

    def test_home_page(self):
        page = self.page
        page.set_viewport_size({"width": 1000, "height": 700})
        page.goto("/admin/")
        film = Film(self.part(page, page.locator("main h1"), 480))
        film.wait(1500)
        customer = Customer.objects.first()
        product = Product.objects.get(name="Olives")
        for number in range(1, 4):
            with self.lock:
                order = Order.objects.create(customer=customer)
                order.lines.create(product=product, unit_price=40, quantity=20 * number)
            self.look()
            self.expect(page.locator("#part-0")).to_contain_text(str(10 + number))
            for _picture in range(8):
                film.wait(150)
        page.wait_for_timeout(3000)
        film.wait(1800)
        film.save("home-moving")
