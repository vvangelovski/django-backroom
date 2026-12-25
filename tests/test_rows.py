"""Labels, rows that open, a filter for several choices, and which copy this is."""

import json

from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.test import SimpleTestCase, override_settings
from shop.admin import OrderAdmin, OrderLineInline, ProductAdmin
from shop.models import Category, Customer, Order, OrderLine, Product, Tag

from backroom import checks
from backroom.dashboard import Table
from backroom.filters import MultipleChoiceFilter

from . import since
from .test_views import AdminTestCase


def changed(cls, **values):
    """For the length of a test."""
    from unittest import mock

    return mock.patch.multiple(cls, create=True, **values)


class RowTestCase(AdminTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Corner shop")
        self.order = Order.objects.create(customer=customer)
        self.line = OrderLine.objects.create(
            order=self.order, product=self.product, quantity=3, unit_price="4.50"
        )


class LabelTests(RowTestCase):
    def test_in_a_list_and_a_form(self):
        self.assertContains(
            self.client.get("/admin/shop/order/"),
            '<span class="br-label br-label-info">Open</span>',
            html=True,
        )
        with changed(ProductAdmin, readonly_fields=["created", "status"]):
            url = f"/admin/shop/product/{self.product.pk}/change/"
            self.assertContains(self.client.get(url), "br-label-")

    def test_a_function_and_a_method(self):
        def stock(model_admin, obj):
            return obj.units_in_stock

        Product.objects.update(units_in_stock=2)
        labels = {
            "stock": lambda value: "danger" if value < 5 else None,
            "discontinued": {False: "success"},
            "unit_price": {},
        }
        with changed(
            ProductAdmin,
            stock=stock,
            status_labels=labels,
            list_display=["name", "stock", "discontinued", "unit_price"],
        ):
            url = "/admin/shop/product/"
            page = self.client.get(url)
            self.assertContains(page, 'br-label-danger">2<')
            self.assertContains(page, 'br-label-success">No<')
            self.assertContains(page, "br-label-neutral")
            Product.objects.update(units_in_stock=20)
            self.assertNotContains(self.client.get(url), "br-label-danger")

    def test_an_unknown_colour(self):
        with changed(OrderAdmin, status_labels={"status": {"open": "blue"}}):
            found = checks.check_model_admins(None)
        self.assertEqual([p.id for p in found if p.id[9] == "E"], ["backroom.E009"])


class DetailsTests(RowTestCase):
    @property
    def url(self):
        return f"/admin/shop/order/row-details/{self.order.pk}/"

    def test_what_it_shows(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Shipper")
        self.assertContains(page, "Order lines", count=1)
        link = f'href="/admin/shop/product/{self.product.pk}/change/"'
        self.assertContains(page, link)
        self.assertContains(page, "4.50")
        self.assertNotContains(page, "<html")
        self.assertNotContains(page, "<input")

    def test_a_list_costs_the_same(self):
        self.client.get("/admin/shop/order/")
        with self.assertNumQueries(FuzzyInt(1, 40)) as with_details:
            page = self.client.get("/admin/shop/order/")
        self.assertContains(page, self.url)
        with changed(OrderAdmin, row_details=[]):
            with self.assertNumQueries(len(with_details)):
                page = self.client.get("/admin/shop/order/")
            self.assertNotContains(page, "br-expand")
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_not_a_query_for_each_line(self):
        def count():
            with self.assertNumQueries(FuzzyInt(1, 40)) as found:
                self.client.get(self.url)
            return len(found)

        count()
        before = count()
        for number in range(5):
            product = Product.objects.create(
                name=f"P{number}", category=self.product.category, unit_price=1
            )
            self.order.lines.create(product=product, quantity=1, unit_price=1)
        self.assertEqual(count(), before)

    def test_permissions(self):
        user = User.objects.create_user("ana", password="pw", is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        may = Permission.objects.get
        user.user_permissions.add(may(codename="view_order"))
        page = self.client.get(self.url)
        self.assertContains(page, "Shipper")
        # Neither the lines, nor links to what they lead to.
        self.assertNotContains(page, "4.50")
        user.user_permissions.add(may(codename="view_orderline"))
        page = self.client.get(self.url)
        self.assertContains(page, "4.50")
        self.assertNotContains(page, "/admin/shop/product/")
        with changed(
            OrderAdmin, get_queryset=lambda self, request: Order.objects.none()
        ):
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_secrets_are_left_out(self):
        with changed(OrderLineInline, secret_fields=["unit_price"]):
            self.assertNotContains(self.client.get(self.url), "4.50")

    def test_many_lines(self):
        for number in range(24):
            product = Product.objects.create(
                name=f"P{number}", category=self.product.category, unit_price=1
            )
            self.order.lines.create(product=product, quantity=1, unit_price=1)
        self.assertContains(self.client.get(self.url), "and 5 more")

    def test_for_this_user_and_with_a_part_of_a_home_page(self):
        def history(model_admin, obj):
            return Table("Visits", ["Day"], [["Monday"]])

        def wanted(model_admin, request, obj):
            return ["history"] if request.user.is_superuser else []

        with changed(OrderAdmin, history=history, get_row_details=wanted):
            self.assertContains(self.client.get(self.url), "Monday")
            User.objects.update(is_superuser=False)
            User.objects.get().user_permissions.add(
                Permission.objects.get(codename="view_order")
            )
            self.assertContains(self.client.get(self.url), "Nothing to show.")

    def test_live(self):
        text = self.client.get("/admin/shop/order/").content.decode()
        note = text.split('data-br-live-note-value="')[1].split('"')[0]
        mark = self.client.get(self.url).content.decode().split('data-mark="')[1][:20]

        def ask(client=self.client):
            sent = {"note": note, "rows": {}, "open": {str(self.order.pk): mark}}
            sent["rows"] = {str(self.order.pk): "x"}
            return client.post(
                "/admin/live/",
                json.dumps(sent),
                content_type="application/json",
                HTTP_X_BACKROOM_LIVE="1",
            )

        self.assertNotContains(ask(), 'action="part"')
        OrderLine.objects.update(quantity=7)
        self.assertContains(ask(), 'action="part"')
        with changed(
            OrderAdmin, get_queryset=lambda self, request: Order.objects.none()
        ):
            self.assertNotContains(ask(), 'action="part"')


class FuzzyInt(int):
    """Any number of queries between these. The test compares them itself."""

    def __new__(cls, low, high):
        self = super().__new__(cls, high)
        self.low, self.high = low, high
        return self

    def __eq__(self, other):
        return self.low <= other <= self.high

    __hash__ = int.__hash__


class MultipleChoiceTests(RowTestCase):
    def setUp(self):
        super().setUp()
        customer = self.order.customer
        self.orders = {"open": self.order}
        for status in ("shipped", "refunded"):
            self.orders[status] = Order.objects.create(customer=customer, status=status)

    def found(self, query, url="/admin/shop/order/"):
        response = self.client.get(f"{url}?{query}")
        self.assertEqual(response.status_code, 200, query)
        return {obj.pk for obj in response.context_data["list"].changelist.result_list}

    def expect(self, query, *statuses):
        wanted = {self.orders[status].pk for status in statuses}
        self.assertEqual(self.found(query), wanted, query)

    def test_choices(self):
        self.expect("status__in=open", "open")
        self.expect("status__in=open,shipped", "open", "shipped")
        self.expect("status__in=open&status__in=shipped", "open", "shipped")
        self.expect("status__in=", *self.orders)
        # Links made for an ordinary filter.
        self.expect("status__exact=refunded", "refunded")

    def test_the_page(self):
        page = self.client.get("/admin/shop/order/?status__in=open,shipped&q=")
        self.assertContains(page, "Open, Shipped</strong>")
        self.assertContains(page, 'name="status__in" value="open,shipped"')
        self.assertContains(page, 'value="open" data-br-query-target="choice" checked')
        found = page.context_data["list"].filters[0]
        self.assertNotIn("status", found.clear_url)
        # Sorting keeps them.
        self.assertRegex(page.content.decode(), r'id="sort-\d+" href="[^"]*%2Cshipped')

    def test_an_address_that_does_not_work(self):
        response = self.client.get("/admin/shop/order/?status__in=open,lost")
        self.assertRedirects(response, "/admin/shop/order/?e=1")

    def test_relations_and_nothing(self):
        first, second = (Tag.objects.create(name=n) for n in "ab")
        tagged = Product.objects.create(
            name="Both", category=self.product.category, unit_price=1
        )
        tagged.tags.add(first, second)
        self.product.tags.clear()
        other = Category.objects.create(name="Other", slug="other")
        with changed(
            ProductAdmin,
            list_filter=[
                ("tags", MultipleChoiceFilter),
                ("category", MultipleChoiceFilter),
                ("supplier", MultipleChoiceFilter),
            ],
        ):
            url = "/admin/shop/product/"
            both = f"tags__in={first.pk},{second.pk}"
            response = self.client.get(f"{url}?{both}")
            rows = response.context_data["list"].changelist.result_list
            self.assertEqual([row.pk for row in rows], [tagged.pk])
            self.assertEqual(self.found(f"{both},~", url), {tagged.pk, self.product.pk})
            self.assertEqual(self.found("tags__in=~", url), {self.product.pk})
            self.assertEqual(self.found(f"category__in={other.pk}", url), set())
            query = f"category__id__exact={other.pk}"
            self.assertEqual(self.found(query, url), set())

    def test_values_with_a_comma(self):
        Customer.objects.create(company="Ham, eggs", city="A, B")
        Customer.objects.create(company="Tea", city="C")
        with changed(
            admin.site._registry[Customer].__class__,
            list_filter=[("city", MultipleChoiceFilter)],
        ):
            url = "/admin/shop/customer/"
            page = self.client.get(url)
            key = page.context_data["list"].filters[0].choices[0]["value"]
            self.assertEqual(key, "A%2C B")
            query = "city__in=A%252C%20B"
            wanted = {Customer.objects.get(city="A, B").pk}
            self.assertEqual(self.found(query, url), wanted)

    @since(5, 0)
    def test_counts(self):
        page = self.client.get("/admin/shop/order/?_facets=True&status__in=open")
        labels = [
            str(choice["display"])
            for choice in page.context_data["list"].filters[0].choices
        ]
        self.assertEqual(labels[:2], ["Open (1)", "Shipped (1)"])

    def test_in_djangos_admin(self):
        page = self.client.get("/django-admin/shop/order/?status__in=open")
        self.assertContains(page, "?status__in=open%2Cshipped")


class EnvironmentTests(AdminTestCase):
    @override_settings(BACKROOM={"ENVIRONMENT": "Staging"})
    def test_everywhere(self):
        for url in ("/admin/", "/admin/shop/order/"):
            page = self.client.get(url)
            self.assertContains(page, "<title>Staging: ")
            self.assertContains(page, "br-label-warning br-environment")
        self.client.logout()
        self.assertContains(self.client.get("/admin/login/"), ">Staging</span>")

    def test_without(self):
        self.assertNotContains(self.client.get("/admin/"), "br-environment")


class EnvironmentCheckTests(SimpleTestCase):
    def test_check(self):
        for value, count in [
            (None, 0),
            ("Test", 0),
            (("Production", "danger"), 0),
            (("Production", "red"), 1),
            (("Production",), 1),
        ]:
            with override_settings(BACKROOM={"ENVIRONMENT": value}):
                self.assertEqual(len(checks.check_settings(None)), count, value)
