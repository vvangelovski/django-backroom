"""What others did while a page was open. The browser's side is in e2e/test_live.py."""

import json
import re
import sys
from datetime import timedelta
from unittest import mock, skipIf

import django
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, SimpleTestCase, override_settings
from django.utils import timezone
from shop.admin import OrderAdmin, ProductAdmin
from shop.models import Category, Customer, Order, Product, Shipper, Supplier

from backroom import hints, live
from backroom.conf import get
from backroom.models import Presence

from . import records_who
from .test_views import AdminTestCase

NOTE = re.compile(r'data-br-live-note-value="([^"]+)"')
PAGE = re.compile(r'data-br-live-page-value="([^"]+)"')
ROW = re.compile(r'data-key="([^"]+)" data-mark="([^"]+)"')


class LiveTestCase(AdminTestCase):
    def open(self, address, client=None):
        html = (client or self.client).get(address).text
        if "/change/" not in address:
            return {"note": NOTE.search(html)[1], "rows": dict(ROW.findall(html))}
        return {"note": NOTE.search(html)[1], "page": PAGE.search(html)[1]}

    def ask(self, sent, client=None, status=200, **more):
        response = (client or self.client).post(
            "/admin/live/",
            json.dumps({**sent, **more}),
            content_type="application/json",
            headers={"X-Backroom-Live": "1"},
        )
        self.assertEqual(response.status_code, status)
        return response.text

    def colleague(self, name="ana", **values):
        user = User.objects.create_superuser(name, password="pw", **values)
        client = Client()
        client.force_login(user)
        return client


class ObjectTests(LiveTestCase):
    def setUp(self):
        super().setUp()
        self.address = f"/admin/shop/product/{self.product.pk}/change/"

    @skipIf(connection.vendor != "sqlite", "Other databases have no such mode")
    @records_who
    def test_who_is_only_recorded_where_it_blocks_no_save(self):
        options = connection.settings_dict["OPTIONS"]
        with mock.patch.dict(options, {"transaction_mode": None}):
            ana = self.colleague(first_name="Ana")
            self.ask(self.open(self.address, ana), ana, editing=True)
            mine = self.open(self.address)
            self.assertFalse(Presence.objects.exists())
            # The rest works.
            Product.objects.update(name="Other")
            self.assertIn("This was changed", self.ask(mine))
        self.ask(self.open(self.address, ana), ana, editing=True)
        self.assertTrue(Presence.objects.exists())

    @records_who
    def test_who_else_has_it_open(self):
        ana = self.colleague(first_name="Ana", last_name="<b>")
        theirs, mine = self.open(self.address, ana), self.open(self.address)
        self.assertNotIn("open", self.ask(theirs, ana))
        self.assertIn("Ana &lt;b&gt; has this open", self.ask(mine))
        self.assertIn("root has this open", self.ask(theirs, ana, editing=True))
        self.assertIn("Ana &lt;b&gt; is editing this", self.ask(mine))
        # Their next page has said so before this one leaves.
        self.ask({**theirs, "page": "next"}, ana, editing=True)
        self.ask(theirs, ana, leaves=True)
        self.assertIn("is editing this", self.ask(mine))
        self.ask({**theirs, "page": "next"}, ana, leaves=True)
        self.assertNotIn("is editing this", self.ask(mine))

    @records_who
    def test_whoever_disappears_is_forgotten(self):
        ana = self.colleague()
        self.ask(self.open(self.address, ana), ana)
        Presence.objects.update(until=timezone.now() - timedelta(seconds=1))
        self.assertNotIn("ana", self.ask(self.open(self.address)))
        self.assertEqual(Presence.objects.count(), 1)

    def test_only_those_who_can_change_it_are_named(self):
        mine = self.open(self.address)
        self.login_with("view_product")
        self.ask(self.open(self.address))
        self.client.force_login(self.superuser)
        self.assertNotIn("limited", self.ask(mine))

    def test_someone_changed_it(self):
        mine = self.open(self.address)
        self.assertNotIn("changed", self.ask(mine))
        ana = self.colleague()
        ana.post(self.address, self.product_data(name="Green tea"))
        self.assertIn("ana changed this", self.ask(mine))
        self.assertNotIn("changed", self.ask(self.open(self.address)))

    def test_something_else_changed_it(self):
        mine = self.open(self.address)
        Product.objects.update(units_in_stock=1)
        self.assertIn("This was changed", self.ask(mine))

    def test_deleted(self):
        mine = self.open(self.address)
        self.product.delete()
        self.assertIn("This was deleted", self.ask(mine))

    def test_a_form_that_came_back_compares_with_what_is_stored(self):
        response = self.client.post(self.address, self.product_data(name=""))
        html = response.text
        mine = {"note": NOTE.search(html)[1], "page": PAGE.search(html)[1]}
        self.assertNotIn("changed", self.ask(mine))

    def test_permission_is_checked_each_time(self):
        self.login_with("change_product")
        mine = self.open(self.address)
        self.ask(mine)
        User.objects.get(username="limited").user_permissions.clear()
        self.ask(mine, status=404)

    def test_an_object_that_is_hidden_from_this_user(self):
        mine = self.open(self.address)
        with mock.patch.object(
            ProductAdmin, "get_queryset", lambda *args: Product.objects.none()
        ):
            answer = self.ask(mine)
        self.assertNotIn("tea", answer)
        self.assertEqual(Presence.objects.count(), 0)

    def test_secrets_are_not_compared(self):
        address = f"/admin/auth/user/{self.superuser.pk}/change/"
        note = live.read(self.superuser, self.open(address)["note"])
        self.assertIn("username", note["names"])
        self.assertNotIn("password", note["names"])

    def test_without_its_table(self):
        with mock.patch.object(
            live, "announce_presence", side_effect=live.DatabaseError
        ):
            Product.objects.update(units_in_stock=1)
            self.assertIn("template", self.ask(self.open(self.address)))


class ListTests(LiveTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.customer = Customer.objects.create(company="A & B")
        cls.orders = [Order.objects.create(customer=cls.customer) for _ in range(3)]

    def test_nothing_new(self):
        mine = self.open("/admin/shop/order/")
        self.assertEqual(len(mine["rows"]), 3)
        answer = self.ask(mine)
        self.assertNotIn("<tr", answer)
        self.assertNotIn("<a", answer)

    def test_changed_row_is_drawn_again(self):
        mine = self.open("/admin/shop/order/")
        order = self.orders[0]
        Order.objects.filter(pk=order.pk).update(status="shipped")
        answer = self.ask(mine)
        self.assertEqual(answer.count("<tr"), 1)
        self.assertIn(f'target="row-{order.pk}"', answer)
        self.assertIn("data-news", answer)
        mine["rows"].update(ROW.findall(answer))
        self.assertNotIn("<tr", self.ask(mine))

    def test_links_in_a_row_are_those_of_the_page(self):
        page = "/admin/shop/order/?status__exact=open"
        mine = self.open(page)
        Customer.objects.update(company="C")
        first = re.search(
            r'<th.*?<a[^>]*href="([^"]+)|field-__str__.*?<a href="([^"]+)',
            self.ask(mine),
        )
        self.assertIn(first[2], self.client.get(page).text)
        self.assertIn("_changelist_filters=status__exact%3Dopen", first[2])

    def test_new_and_gone(self):
        mine = self.open("/admin/shop/order/?status__exact=open")
        Order.objects.create(customer=self.customer)
        Order.objects.create(customer=self.customer, status="shipped")
        Order.objects.filter(pk=self.orders[0].pk).update(status="shipped")
        self.orders[1].delete()
        answer = self.ask(mine)
        self.assertIn("1 new", answer)
        self.assertIn("2 gone", answer)
        self.assertEqual(answer.count('action="gone"'), 2)
        self.assertIn("?status__exact=open", answer)

    def test_new_on_a_list_with_pages(self):
        with mock.patch.object(OrderAdmin, "list_per_page", 2):
            mine = self.open("/admin/shop/order/")
            self.assertNotIn(" new", self.ask(mine))
            Order.objects.create(customer=self.customer)
            self.assertIn("1 new", self.ask(mine))

    def test_new_where_keys_do_not_count_up(self):
        rows = Order.objects.order_by("-pk")
        shown = [str(order.pk) for order in rows[:2]]
        note = {"slice": [0, 2]}
        self.assertEqual(live.arrivals(rows, note, shown, 0), 0)
        Order.objects.create(customer=self.customer)
        self.assertEqual(live.arrivals(rows, note, shown, 0), 1)
        # The next page moved up.
        rows.first().delete()
        rows.first().delete()
        self.assertEqual(live.arrivals(rows, note, shown, 1), 0)

    def test_rows_with_boxes_are_only_offered(self):
        Shipper.objects.create(name="Fast", phone="1")
        mine = self.open("/admin/shop/shipper/")
        Shipper.objects.update(phone="2")
        answer = self.ask(mine)
        self.assertNotIn("<tr", answer)
        self.assertIn("1 changed", answer)

    def test_rows_this_user_may_not_see(self):
        mine = self.open("/admin/shop/order/")
        hidden = self.orders[0].pk
        mine["rows"][str(hidden)] = ""
        with mock.patch.object(
            OrderAdmin, "get_queryset", lambda *args: Order.objects.exclude(pk=hidden)
        ):
            answer = self.ask(mine)
        self.assertNotIn(f'data-key="{hidden}"', answer)

    def test_permission_is_checked_each_time(self):
        self.login_with("view_order")
        mine = self.open("/admin/shop/order/")
        self.ask(mine)
        User.objects.get(username="limited").user_permissions.clear()
        self.ask(mine, status=404)

    def test_malformed(self):
        mine = self.open("/admin/shop/order/")
        for change in [{"rows": []}, {"rows": {"x": ""}}, {"note": "x"}, {"note": 1}]:
            self.ask({**mine, **change}, status=404)

    def test_a_count_is_not_needed(self):
        mine = self.open("/admin/shop/order/")
        with self.assertNumQueries(5) as queries:
            self.ask(mine)
        self.assertFalse([q for q in queries if "COUNT(*)" in q["sql"]])

    def test_nothing_in_a_pop_up(self):
        response = self.client.get("/admin/shop/order/?_popup=1")
        self.assertNotContains(response, "data-live")


class AccessTests(LiveTestCase):
    address = "/admin/shop/supplier/"

    def test_logged_out(self):
        self.ask(self.open(self.address), Client(), status=302)

    def test_a_page_that_asks_for_news_lost_nothing(self):
        sent = self.open(f"/admin/shop/product/{self.product.pk}/change/")
        address = f"/admin/shop/product/{self.product.pk}/change/"
        self.client.logout()
        self.client.post(address, sent, headers={"X-Backroom-Live": "1"})
        self.assertNotContains(self.client.get("/admin/login/"), "nothing was saved")
        self.client.post(address, sent)
        self.assertContains(self.client.get("/admin/login/"), "nothing was saved")

    def test_someone_else_logged_in(self):
        mine = self.open(self.address)
        self.ask(mine, self.colleague(), status=404)

    def test_other_sites_cannot_ask(self):
        response = self.client.post(
            "/admin/live/",
            json.dumps(self.open(self.address)),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get("/admin/live/").status_code, 404)

    def test_works_with_a_new_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        self.ask(self.open(self.address, client), client)

    @override_settings(SESSION_SAVE_EVERY_REQUEST=True)
    def test_does_not_keep_anyone_logged_in(self):
        mine = self.open(self.address)
        self.assertIn("sessionid", self.client.get(self.address).cookies)
        for sent, status in [(mine, 200), ({"note": "x"}, 404)]:
            response = self.client.post(
                "/admin/live/",
                json.dumps(sent),
                content_type="application/json",
                headers={"X-Backroom-Live": "1"},
            )
            self.assertEqual(response.status_code, status)
            self.assertNotIn("sessionid", response.cookies)

    def test_middleware_that_reads_the_session_afterwards(self):
        found = []

        def middleware(get_response):
            def answer(request):
                response = get_response(request)
                session = request.session
                session["seen"] = 1
                found.append(("seen" in session, session.get("seen"), session["seen"]))
                return response

            return answer

        mine = self.open(self.address)
        name = f"{__name__}.after_the_view"
        after = [*settings.MIDDLEWARE, name]
        later = override_settings(MIDDLEWARE=after, SESSION_SAVE_EVERY_REQUEST=True)
        with mock.patch(name, middleware, create=True), later:
            client = Client()
            client.force_login(self.superuser)
            self.ask(mine, client)
        self.assertEqual(found, [(True, 1, 1)])
        self.assertNotIn("seen", client.session)

    def test_messages_wait_for_a_page(self):
        mine = self.open(self.address)
        self.client.post(
            f"/admin/shop/category/{Category.objects.create(name='X', slug='x').pk}/delete/",
            {"post": "yes"},
        )
        self.ask(mine)
        self.assertContains(self.client.get(self.address), "was deleted successfully")

    @override_settings(BACKROOM={"LIVE": False})
    def test_turned_off(self):
        self.assertNotContains(self.client.get(self.address), "data-live")

    def test_turned_off_for_one_model(self):
        mine = self.open(self.address)
        with mock.patch.object(
            admin.site._registry[Supplier].__class__, "live", False, create=True
        ):
            self.assertNotContains(self.client.get(self.address), "data-live")
            self.ask(mine, status=404)

    def test_a_slow_list_is_asked_for_less_often(self):
        mine = self.open(self.address)
        with mock.patch.object(live, "monotonic", side_effect=[0, 2]):
            response = self.client.post(
                "/admin/live/",
                json.dumps(mine),
                content_type="application/json",
                headers={"X-Backroom-Live": "1"},
            )
        self.assertEqual(response.headers["X-Backroom-Wait"], "100")


class StreamTests(AdminTestCase):
    def test_not_in_an_ordinary_process(self):
        self.assertEqual(self.client.get("/admin/live/stream/?x").status_code, 404)

    def test_beside_atomic_requests(self):
        with mock.patch.dict(connection.settings_dict, ATOMIC_REQUESTS=True):
            response = self.client.get("/admin/live/stream/?topic=x")
        self.assertEqual(response.status_code, 404)

    @override_settings(BACKROOM={"LIVE": "stream", "LIVE_REDIS": "redis://localhost"})
    def test_a_library_that_is_there_but_broken(self):
        """Installing it won't help then, so the check says what's wrong with it."""
        for error, is_told in [
            (ModuleNotFoundError("No module named 'redis'", name="redis"), False),
            (ModuleNotFoundError("No module named 'other'", name="other"), True),
            (ImportError("cannot import name 'x' from 'redis'", name="redis"), True),
            (ImportError("no pq wrapper available."), True),
        ]:
            broken = mock.Mock(**{"find_spec.side_effect": error})
            finders = [broken, *sys.meta_path]
            with self.subTest(error=error), mock.patch.dict(sys.modules):
                for name in [n for n in sys.modules if n.split(".")[0] == "redis"]:
                    del sys.modules[name]
                with mock.patch.object(sys, "meta_path", finders):
                    (warning,) = hints.check_stream(None)
                self.assertIn("needs the package redis", warning.msg)
                self.assertEqual(str(error) in (warning.hint or ""), is_told)

    @skipIf(
        connection.vendor == "postgresql" and django.VERSION >= (4, 2),
        "That's in test_stream.py.",
    )
    @override_settings(BACKROOM={"LIVE": "stream"})
    def test_without_postgresql(self):
        self.assertEqual([w.id for w in hints.check_stream(None)], ["backroom.W006"])
        response = self.client.get("/admin/shop/supplier/")
        self.assertContains(response, "data-br-live-note-value")
        self.assertNotContains(response, "data-br-live-stream-value")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            live.changed(self.product)
        self.assertEqual(callbacks, [])


class SettingTests(SimpleTestCase):
    def test_default(self):
        self.assertEqual(get("LIVE"), "poll")
        self.assertEqual(hints.check_stream(None), [])

    @override_settings(BACKROOM={"LIVE": True})
    def test_unknown_value(self):
        self.assertEqual([e.id for e in hints.check_stream(None)], ["backroom.E008"])
