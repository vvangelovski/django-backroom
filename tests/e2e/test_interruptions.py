"""Lost connections, expired logins and slow answers must not lose any work."""

import time
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.handlers.wsgi import WSGIHandler
from django.core.management import call_command
from django.http import HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from shop.admin import OrderAdmin
from shop.models import Category, Order, Product, Shipper

from backroom.actions import action
from backroom.autocomplete import AutocompleteView
from backroom.formview import FormView
from backroom.search import SearchView
from backroom.views import ActionView

from .browser import BrowserTestCase

PRESS_TWO = """async ([first, second]) => {
  first.click();
  while (!second.disabled) await new Promise((done) => setTimeout(done, 20));
  second.click();
  return second.disabled;
}"""


class InterruptionTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        super().setUp()
        self.addCleanup(self.page.context.set_offline, False)

    def slow(self, view, method):
        """Make one of our views take a while."""
        original = getattr(view, method)

        def wait(*args, **kwargs):
            time.sleep(0.7)
            return original(*args, **kwargs)

        patcher = mock.patch.object(view, method, wait)
        patcher.start()
        self.addCleanup(patcher.stop)

    def save(self):
        self.page.get_by_role("button", name="Save", exact=True).click()

    def log_in(self, page):
        page.get_by_label("Username").fill("root")
        page.get_by_label("Password").fill("pw")
        page.get_by_role("button", name="Log in").click()

    def test_the_project_asks_for_something_first(self):
        answer = WSGIHandler.get_response

        def guard(handler, request):
            """Like a project's middleware that has people confirm who they are."""
            if "/product/" in request.path and expired:
                return HttpResponseRedirect("/admin/password_change/")
            return answer(handler, request)

        expired = []
        patcher = mock.patch.object(WSGIHandler, "get_response", guard)
        patcher.start()
        self.addCleanup(patcher.stop)
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")
        expired.append(True)
        self.save()
        alert = self.page.get_by_role("alert")
        self.expect(alert).to_contain_text("asks for something else first")
        self.expect(self.page.get_by_label("Name")).to_have_value("Hot ajvar")
        with self.page.context.expect_page() as other:
            alert.get_by_role("link", name="Open it in a new tab").click()
        other.value.wait_for_url("**/password_change/")
        expired.clear()
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        product.refresh_from_db()
        self.assertEqual(product.name, "Hot ajvar")

    def test_save_without_a_connection(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")
        self.page.context.set_offline(True)
        self.save()
        self.expect(self.page.get_by_role("alert")).to_contain_text("no connection")
        self.expect(self.page.get_by_label("Name")).to_have_value("Hot ajvar")
        # The edit still counts as unsaved.
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.page.get_by_role("link", name="Orders").first.click()
        self.expect(self.page.get_by_label("Name")).to_have_value("Hot ajvar")

        self.page.context.set_offline(False)
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        product.refresh_from_db()
        self.assertEqual(product.name, "Hot ajvar")

    def test_connection_lost_while_saving(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")

        def lose(route):
            is_save = route.request.method == "POST"
            route.abort() if is_save else route.continue_()

        self.page.route("**/change/", lose)
        self.save()
        self.expect(self.page.get_by_role("alert")).to_contain_text(
            "may or may not have been saved"
        )
        self.page.unroute("**/change/")
        # Turbo reports it as well.
        self.assertEqual(self.problems, ["Failed to fetch"])
        self.problems.clear()
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()

    def test_server_error_while_saving(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")
        self.page.route(
            "**/change/",
            lambda route: route.fulfill(
                status=500, content_type="text/html", body="<h1>Server Error</h1>"
            ),
        )
        self.save()
        alert = self.page.get_by_role("alert")
        self.expect(alert).to_contain_text("error 500")
        with self.page.context.expect_page() as tab:
            alert.get_by_role("link", name="Show its answer").click()
        self.expect(tab.value.get_by_role("heading")).to_have_text("Server Error")
        tab.value.close()
        self.expect(self.page.get_by_label("Name")).to_have_value("Hot ajvar")
        self.page.unroute("**/change/")
        self.problems.clear()
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()

    def test_popup_after_the_login_expired(self):
        self.page.goto("/admin/shop/product/add/")
        Session.objects.all().delete()
        self.page.get_by_role("link", name="Add another category").click()
        frame = self.page.frame_locator(".br-dialog iframe")
        self.expect(frame.get_by_role("link", name="Log in")).to_be_visible()
        self.problems.clear()

    def test_search_box_after_the_login_expired(self):
        self.page.goto("/admin/")
        Session.objects.all().delete()
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("ajv")
        dialog = self.page.get_by_role("dialog")
        self.expect(dialog.get_by_role("link", name="Log in")).to_be_visible()
        self.expect(dialog).not_to_contain_text("saved")

    def test_save_after_the_login_expired(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")
        Session.objects.all().delete()
        self.save()
        self.expect(self.page.get_by_role("alert")).to_contain_text("logged out")
        with self.page.context.expect_page() as tab:
            self.page.get_by_role("link", name="Log in in a new tab").click()
        self.log_in(tab.value)
        self.expect(tab.value.get_by_text("Close this tab")).to_be_visible()
        tab.value.close()
        self.expect(self.page.get_by_label("Name")).to_have_value("Hot ajvar")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()

    def test_action_and_list_after_the_login_expired(self):
        self.page.goto("/admin/shop/order/?status__exact=open")
        Session.objects.all().delete()
        self.page.get_by_role("button", name="Mark as shipped").first.click()
        self.expect(self.page.get_by_role("alert")).to_contain_text("logged out")
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("ajvar")
        self.expect(self.page.locator(".br-palette")).to_contain_text("logged out")
        self.page.keyboard.press("Escape")
        # Links lead to the login page, and from there to where they were going.
        self.page.get_by_role("link", name="Customer", exact=True).click()
        self.log_in(self.page)
        self.expect(self.heading("Orders")).to_be_visible()

    def test_list_edits_survive_a_lost_connection(self):
        self.page.goto("/admin/shop/shipper/")
        self.page.get_by_label("Phone: Quick Parcel").fill("555 0100")
        self.page.context.set_offline(True)
        self.page.get_by_role("button", name="Save changes").click()
        self.expect(self.page.get_by_role("alert")).to_contain_text("no connection")
        self.page.context.set_offline(False)
        self.page.get_by_role("button", name="Save changes").click()
        self.expect(self.page.get_by_text("1 shipper was changed")).to_be_visible()
        self.assertTrue(Shipper.objects.filter(phone="555 0100").exists())

    def test_search_without_a_connection(self):
        self.page.goto("/admin/shop/product/")
        self.page.context.set_offline(True)
        self.page.get_by_role("searchbox", name="Search").fill("smoked")
        self.page.get_by_role("button", name="Search", exact=True).click()
        self.expect(self.page.get_by_role("alert")).to_contain_text("still the old one")
        self.assertLessEqual(set(self.problems), {"Failed to fetch"})
        self.problems.clear()

    def test_one_action_at_a_time(self):
        self.page.goto("/admin/shop/order/?status__exact=open")
        count = Order.objects.filter(status="open").count()
        self.slow(ActionView, "post")
        buttons = self.page.get_by_role("button", name="Mark as shipped")
        # Playwright waits for pages to load, so press the second one from inside.
        is_disabled = buttons.evaluate_all(PRESS_TWO)
        self.assertTrue(is_disabled)
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_visible()
        self.expect(buttons).to_have_count(count - 1)
        self.expect(buttons.nth(0)).to_be_enabled()
        self.assertEqual(Order.objects.filter(status="open").count(), count - 1)

    def test_save_while_a_lookup_is_loading(self):
        order = Order.objects.filter(status="open").first()
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.slow(AutocompleteView, "get")
        box = self.page.get_by_role("combobox", name="Customer")
        box.fill("Green Fork")
        self.save()
        self.expect(self.page.get_by_text("changed successfully")).to_be_visible()
        order.refresh_from_db()
        self.assertEqual(order.customer.company, "Green Fork")

    def test_enter_before_the_first_answer_of_the_search(self):
        self.page.goto("/admin/")
        self.slow(SearchView, "get")
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("Ajvar")
        self.page.keyboard.press("Enter")
        self.expect(self.heading("Ajvar")).to_be_visible()

    def test_click_save_right_after_typing_in_a_line(self):
        order = Order.objects.filter(status="open").first()
        for seconds in [0, 0.05, 0.12, 0.3]:
            self.page.goto(f"/admin/shop/order/{order.pk}/change/")
            save = self.page.get_by_role("button", name="Save and continue editing")
            save.scroll_into_view_if_needed()
            spot = save.bounding_box()
            box = self.page.get_by_role("combobox", name="Product").first
            box.click()
            self.page.keyboard.press("Control+a")
            self.page.keyboard.type("Salt cod" if seconds in (0, 0.12) else "Olives")
            self.page.wait_for_timeout(seconds * 1000)
            # As a person does it: nothing may move between pressing and letting go.
            self.page.mouse.move(spot["x"] + 20, spot["y"] + 10)
            self.page.mouse.down()
            self.page.wait_for_timeout(80)
            self.page.mouse.up()
            self.expect(self.page.get_by_text("changed successfully")).to_be_visible()

    def test_save_with_a_lookup_that_finds_nothing(self):
        order = Order.objects.filter(status="open").first()
        self.page.goto(f"/admin/shop/order/{order.pk}/change/")
        self.slow(AutocompleteView, "get")
        box = self.page.get_by_role("combobox", name="Customer")
        box.fill("Nobody")
        self.save()
        warning = self.page.locator('[data-field="customer"]').get_by_role("alert")
        self.expect(warning).to_contain_text("Choose one from the list")

    # Forms that Turbo doesn't send

    def answer(self, pattern, **answer):
        self.page.route(pattern, lambda route: route.fulfill(**answer))
        self.addCleanup(self.problems.clear)

    def open_popup(self):
        self.page.goto("/admin/shop/product/add/")
        self.page.get_by_role("link", name="Add another category").click()
        return self.page.frame_locator(".br-dialog iframe")

    def test_server_error_in_a_popup(self):
        frame = self.open_popup()
        frame.get_by_label("Name").fill("Cheese")
        self.answer("**/category/add/**", status=502, body="<h1>Bad gateway</h1>")
        frame.get_by_role("button", name="Save").click()
        self.expect(frame.get_by_role("alert")).to_contain_text("error 502")
        self.expect(frame.get_by_label("Name")).to_have_value("Cheese")
        self.page.unroute("**/category/add/**")
        frame.get_by_role("button", name="Save").click()
        self.expect(self.page.locator(".br-dialog")).to_have_count(0)
        category = self.page.get_by_label("Category", exact=True)
        self.expect(category.locator("option:checked")).to_have_text("Cheese")

    def test_mistake_in_a_popup(self):
        frame = self.open_popup()
        frame.get_by_role("button", name="Save").click()
        self.expect(frame.get_by_text("This field is required.").first).to_be_visible()
        frame.get_by_label("Name").fill("Cheese")
        frame.get_by_role("button", name="Save").click()
        self.expect(self.page.locator(".br-dialog")).to_have_count(0)
        self.problems.clear()

    def test_action_whose_answer_gets_lost(self):
        self.page.goto("/admin/shop/order/?status__exact=open")
        self.page.route("**/row-action/**", lambda route: route.abort())
        button = self.page.get_by_role("button", name="Mark as shipped").first
        button.click()
        alert = self.page.get_by_role("alert")
        self.expect(alert).to_contain_text("may or may not have been done")
        self.expect(button).to_be_enabled()
        self.problems.clear()

    def test_action_that_answers_with_a_file(self):
        @action(description="Export", permissions=["ship"])
        def export(admin, request, obj):
            response = HttpResponse("a,b", content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="order.csv"'
            return response

        with mock.patch.object(OrderAdmin, "mark_shipped", export):
            self.page.goto("/admin/shop/order/?status__exact=open")
            button = self.page.get_by_role("button", name="Export").first
            with self.page.expect_download() as download:
                button.click()
            self.assertEqual(download.value.suggested_filename, "order.csv")
            self.expect(button).to_be_enabled()

    def test_action_that_answers_with_text(self):
        # Such as something that a stranger sent. It mustn't run as a page of the admin.
        @action(description="Show body", permissions=["ship"])
        def show(admin, request, obj):
            body = "<script>document.title = 'ran'</script><h1>Hello</h1>"
            return HttpResponse(body, content_type=self.content_type)

        with mock.patch.object(OrderAdmin, "mark_shipped", show):
            self.content_type = "text/plain"
            self.page.goto("/admin/shop/order/?status__exact=open")
            self.page.get_by_role("button", name="Show body").first.click()
            self.expect(self.page.get_by_text("<h1>Hello</h1>")).to_be_visible()
            self.assertNotEqual(self.page.title(), "ran")
            self.content_type = "image/svg+xml"
            self.page.goto("/admin/shop/order/?status__exact=open")
            # Right after an action, more taps are ignored.
            self.page.wait_for_timeout(1200)
            with self.page.expect_download():
                self.page.get_by_role("button", name="Show body").first.click()

    def test_mistake_after_an_upgrade(self):
        self.page.goto("/admin/shop/product/add/")
        self.page.get_by_label("Name").fill("Quince")
        with self.settings(BACKROOM={"ACCENT": "#123456"}):
            self.save()
            self.expect(self.page.get_by_text("Nothing was saved yet")).to_be_visible()
            self.expect(self.page.get_by_label("Name")).to_have_value("Quince")
            # Long enough for another load to have happened.
            self.page.wait_for_timeout(500)
            self.expect(self.page.get_by_label("Name")).to_have_value("Quince")

    def test_removing_your_own_rights_is_saved(self):
        user = User.objects.get(username="root")
        self.page.goto(f"/admin/auth/user/{user.pk}/change/")
        self.page.get_by_label("Superuser status").uncheck()
        self.save()
        self.page.get_by_label("Remove my access anyway").check()
        self.save()
        self.expect(self.page.get_by_label("Remove my access anyway")).to_have_count(0)
        self.expect(self.page.get_by_text("it wasn’t saved")).to_have_count(0)
        user.refresh_from_db()
        self.assertFalse(user.is_superuser)

    def test_tapping_before_the_scripts_are_there(self):
        self.page.goto("/admin/shop/order/?status__exact=open")
        before = Order.objects.filter(status="open").count()
        button = self.page.get_by_role("button", name="Mark as shipped").first
        spot = button.bounding_box()
        late = self.page.context.new_cdp_session(self.page)
        late.send("Network.setCacheDisabled", {"cacheDisabled": True})

        def wait(route):
            time.sleep(1)
            route.continue_()

        self.page.route("**/backroom/app.js", wait)
        button.click(no_wait_after=True)
        for _ in range(15):
            self.page.wait_for_timeout(150)
            self.page.mouse.click(spot["x"] + 20, spot["y"] + 8)
        self.page.wait_for_timeout(1500)
        self.assertEqual(Order.objects.filter(status="open").count(), before - 1)

    def test_action_that_answers_with_a_page(self):
        @action(description="Send", permissions=["ship"])
        def ask(admin, request, obj):
            return TemplateResponse(
                request,
                "backroom/message.html",
                {**admin.admin_site.each_context(request), "title": "Which van?"},
            )

        with mock.patch.object(OrderAdmin, "mark_shipped", ask):
            self.page.goto("/admin/shop/order/?status__exact=open")
            self.page.get_by_role("button", name="Send").first.click()
            self.expect(
                self.page.get_by_role("heading", name="Which van?")
            ).to_be_visible()
        # Its scripts work too.
        self.page.get_by_role("link", name="Products").first.click()
        self.expect(self.page.get_by_role("heading", name="Products")).to_be_visible()

    def test_enter_twice_saves_once(self):
        self.page.goto("/admin/shop/category/add/")
        self.page.get_by_label("Name").fill("Twice")
        self.slow(FormView, "post")
        for pause in [0, 60, 200, 300]:
            self.page.keyboard.press("Enter")
            self.page.wait_for_timeout(pause)
        self.expect(self.page.get_by_text("added successfully")).to_be_visible()
        self.page.wait_for_timeout(1000)
        self.assertEqual(Category.objects.filter(name="Twice").count(), 1)

    def test_someone_else_logged_in(self):
        product = Product.objects.get(name="Ajvar")
        self.page.goto(f"/admin/shop/product/{product.pk}/change/")
        self.page.get_by_label("Name").fill("Hot ajvar")
        get_user_model().objects.create_superuser("farah", password="pw")
        self.client.login(username="farah", password="pw")
        value = self.client.cookies["sessionid"].value
        self.page.context.add_cookies(
            [{"name": "sessionid", "value": value, "url": self.live_server_url}]
        )
        self.save()
        self.expect(self.page.get_by_role("alert")).to_contain_text("as farah")
        product.refresh_from_db()
        self.assertEqual(product.name, "Ajvar")

    # Edits in a list

    def test_list_edits_before_doing_something_else(self):
        self.page.goto("/admin/shop/shipper/")
        box = self.page.get_by_role("textbox", name="Phone").first
        questions = []

        def refuse(dialog):
            questions.append(dialog.message)
            dialog.dismiss()

        self.page.on("dialog", refuse)
        box.press_sequentially("555")
        typed = box.input_value()
        self.page.get_by_role("columnheader").get_by_role("link").first.click()
        self.page.get_by_role("checkbox", name="Select", exact=False).nth(1).check()
        self.page.get_by_label("Action").select_option(index=1)
        # Not under the bar with Save.
        self.page.get_by_role("button", name="Run").click()
        self.page.wait_for_timeout(300)
        self.assertEqual(len(questions), 2)
        self.expect(box).to_have_value(typed)

    def test_tapping_on_after_the_rows_moved(self):
        self.page.goto("/admin/shop/order/?status__exact=open")
        before = Order.objects.filter(status="open").count()
        spot = self.page.get_by_role(
            "button", name="Mark as shipped"
        ).first.bounding_box()
        for _ in range(12):
            self.page.mouse.click(spot["x"] + 20, spot["y"] + 8)
            self.page.wait_for_timeout(150)
        self.expect(self.page.get_by_text("is marked as shipped")).to_be_visible()
        self.assertEqual(Order.objects.filter(status="open").count(), before - 1)
        self.page.wait_for_timeout(800)
        self.page.get_by_role("button", name="Mark as shipped").first.click()
        self.page.wait_for_timeout(1000)
        self.assertEqual(Order.objects.filter(status="open").count(), before - 2)
