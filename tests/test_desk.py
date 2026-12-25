"""Who may do what in examples/shop/desk. How it looks and moves is in tests/e2e."""

from io import StringIO
from unittest import mock

from desk.models import PackedLine
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.test import TestCase
from shop.models import Order

DESK = "/admin/desk/deskorder/"


@mock.patch("desk.courier.DELAY", 0)
class DeskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_shop", verbosity=0, stdout=StringIO())
        User.objects.create_superuser("root", password="pw")
        viewer = User.objects.create_user("viewer", password="pw", is_staff=True)
        viewer.user_permissions.set(
            Permission.objects.filter(codename__in=["view_deskorder", "view_customer"])
        )
        User.objects.create_user("other", password="pw", is_staff=True)

    def log_in(self, name):
        self.client.force_login(User.objects.get(username=name))

    def test_pages_open(self):
        self.log_in("root")
        order = Order.objects.filter(status="shipped").first()
        parts = ["courier", "notes", "status", "peek", "about/orders", "about/contact"]
        addresses = [f"{order.pk}/{part}/" for part in ["change", *parts]]
        addresses += ["", "add/", "board/", "raise-prices/", "customer/?customer=1"]
        for address in [*addresses, "customer/?customer=x", "customer/"]:
            with self.subTest(address):
                self.assertEqual(self.client.get(DESK + address).status_code, 200)

    def test_a_long_column_on_the_board_says_so(self):
        self.log_in("root")
        Order.objects.update(status="shipped")
        page = self.client.get(f"{DESK}board/")
        count = Order.objects.count()
        self.assertContains(page, f">All {count}</a>", count=1)

    def test_a_percentage_that_is_too_high(self):
        self.log_in("root")
        page = self.client.get(f"{DESK}raise-prices/", {"percent": "500"})
        self.assertContains(page, "less than or equal to 100")
        self.assertNotContains(page, "<li>percent")

    def test_someone_who_may_only_look(self):
        order = Order.objects.filter(status="shipped").first()
        line = order.lines.first()
        changes = [
            ("notes", {"text": "Hello"}),
            ("status", {"status": "open"}),
            ("move", {"status": "open"}),
            ("pack", {"line": line.pk, "packed": "1"}),
        ]
        for name in ("viewer", "other"):
            self.log_in(name)
            for part, data in changes:
                with self.subTest(user=name, part=part):
                    response = self.client.post(f"{DESK}{order.pk}/{part}/", data)
                    self.assertEqual(response.status_code, 403)
            for page in ("board/", "raise-prices/"):
                self.assertEqual(self.client.get(DESK + page).status_code, 403)
        for part in ("courier", "notes", "peek", "about/orders"):
            response = self.client.get(f"{DESK}{order.pk}/{part}/")
            self.assertEqual(response.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")
        self.assertFalse(PackedLine.objects.exists())

    def test_line_of_another_order(self):
        self.log_in("root")
        first, second = Order.objects.all()[:2]
        data = {"line": second.lines.first().pk, "packed": "1"}
        response = self.client.post(f"{DESK}{first.pk}/pack/", data)
        self.assertEqual(response.status_code, 404)
