"""
More rows in a page must not add more queries than they do in Django's admin. This compares
how the two grow, not how many queries a page takes, which differs between versions of Django.
"""

import re
from collections import Counter
from unittest import mock

from django.contrib.auth.models import Permission, User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from shop.admin import OrderLineInline, ProductAdmin
from shop.models import Category, Customer, Order, Product, Shipper, Supplier

from .test_views import AdminTestCase

BACKROOM, DJANGO = "/admin", "/django-admin"
FEW, MANY = 1, 20
TICK = r'<input[^>]*name="_selected_action"[^>]*>'


def pattern(sql):
    """Without the values, so that the same query for another row looks the same."""
    sql = re.sub(r"'(?:[^']|'')*'", "?", sql)
    sql = re.sub(r'(SAVEPOINT) ".*"', r"\1", sql)
    return re.sub(r"\b\d+\b", "?", re.sub(r"IN \([^()]*\)", "IN (?)", sql))


class QueryGrowthTests(AdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Product.objects.all().delete()
        cls.order = Order.objects.create(
            customer=Customer.objects.create(company="Big")
        )
        # Not the superuser, whose permissions take no queries.
        cls.clerk = User.objects.create_user("clerk", is_staff=True)
        cls.clerk.user_permissions.set(
            Permission.objects.filter(content_type__app_label="shop")
        )

    def setUp(self):
        super().setUp()
        self.client.force_login(self.clerk)
        self.rows = 0

    def grow(self, rows):
        """Every row leads to related objects of its own."""
        for number in range(self.rows, rows):
            product = Product.objects.create(
                name=f"Tea {number}",
                category=Category.objects.create(name=f"Kind {number}"),
                supplier=Supplier.objects.create(name=f"Farm {number}"),
                unit_price=1,
            )
            order = Order.objects.create(
                customer=Customer.objects.create(company=f"Shop {number}"),
                shipper=Shipper.objects.create(name=f"Van {number}"),
            )
            for each in (order, self.order):
                each.lines.create(product=product, quantity=1, unit_price=1)
        self.rows = rows

    def queries(self, url, shown, rows):
        """How often the page sends each query, once everything that's cached is."""
        self.client.get(url)
        with CaptureQueriesContext(connection) as captured:
            page = self.client.get(url)
        self.assertEqual(len(set(re.findall(shown, page.text))), rows, url)
        return Counter(pattern(query["sql"]) for query in captured)

    def assert_grows_no_more(self, path, shown, extra=0):
        """
        More rows must not add more queries than in Django's admin. ``shown`` finds
        the rows in the page. ``extra`` of them are there besides those of ``grow()``.
        """
        roots = (DJANGO, BACKROOM)
        self.grow(FEW)
        few = [self.queries(root + path, shown, FEW + extra) for root in roots]
        self.grow(MANY)
        many = [self.queries(root + path, shown, MANY + extra) for root in roots]
        theirs, ours = (after - before for before, after in zip(few, many))
        # Added up, since the same look-up isn't always written in the same way.
        self.assertLessEqual(sum(ours.values()), sum(theirs.values()), ours - theirs)

    def test_list_of_products(self):
        self.assert_grows_no_more("/shop/product/", TICK)

    def test_list_of_orders(self):
        self.assert_grows_no_more("/shop/order/", TICK, extra=1)

    def test_list_to_edit(self):
        with mock.patch.multiple(
            ProductAdmin, list_editable=["category", "unit_price"]
        ):
            self.assert_grows_no_more("/shop/product/", r'name="form-(\d+)-unit_price"')

    def form(self, **options):
        path = f"/shop/order/{self.order.pk}/change/"
        with mock.patch.multiple(OrderLineInline, **options):
            self.assert_grows_no_more(path, r'name="lines-(\d+)-quantity"')

    def test_rows_that_look_up(self):
        self.form(autocomplete_fields=["product"])

    def test_rows_that_choose_in_a_list(self):
        self.form(autocomplete_fields=[], raw_id_fields=["product"])

    def test_rows_that_choose_in_a_select(self):
        self.form(autocomplete_fields=[])
