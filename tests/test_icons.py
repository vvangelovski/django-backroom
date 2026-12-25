"""Icons of models, and those in messages."""

from unittest import mock

from django.contrib import admin, messages
from django.contrib.auth.models import Group, User
from django.contrib.messages.storage.base import Message
from django.test import SimpleTestCase, TestCase, override_settings
from shop.admin import ProductAdmin
from shop.models import Order, OrderLine, Product

from backroom import icons
from backroom.checks import check_model_admins, check_settings
from backroom.templatetags.backroom import icon, message_icon, message_kind


class IconTests(SimpleTestCase):
    def test_every_guess_is_shipped(self):
        self.assertLessEqual({*icons.WORDS, icons.DEFAULT}, set(icons.shipped()))

    def test_guess(self):
        self.assertEqual(icons.guess(Order), "shopping-cart")
        self.assertEqual(icons.guess(OrderLine), "shopping-cart")
        self.assertEqual(icons.guess(type("OrderStatusXYZ", (), {})), "shopping-cart")
        self.assertEqual(icons.guess(type("CustomerOrder", (), {})), "shopping-cart")
        self.assertEqual(icons.guess(type("FAQ", (), {})), "circle-help")
        self.assertEqual(icons.guess(type("Zyx", (), {})), icons.DEFAULT)

    def test_which_choice_comes_first(self):
        chosen = {"shop": "store", "shop.product": "gift"}
        plain, own = mock.Mock(spec=[]), mock.Mock(icon="ship", spec=["icon"])
        self.assertEqual(icons.for_model(Product, own, chosen), "gift")
        self.assertEqual(icons.for_model(Order, own, chosen), "ship")
        self.assertEqual(icons.for_model(Order, plain, chosen), "store")
        # A method or an unknown name isn't a choice.
        other = mock.Mock(icon=lambda: "x", spec=["icon"])
        self.assertEqual(icons.for_model(Order, other, {}), "shopping-cart")
        other.icon = "nonsense"
        self.assertEqual(icons.for_model(Order, other, {}), "shopping-cart")

    def test_drawing(self):
        self.assertIn('aria-hidden="true"><path', icon("plus"))
        self.assertIn('><circle r="2"/></svg>', icon('<circle r="2"/>'))
        # A name can't bring HTML of its own.
        self.assertEqual(icon("x<script>"), icon(icons.DEFAULT))

    def test_messages(self):
        for level, kind, name in [
            (messages.SUCCESS, "success", "circle-check"),
            (messages.INFO, "info", "info"),
            (messages.WARNING, "warning", "triangle-alert"),
            (messages.ERROR, "error", "circle-alert"),
            (99, "error", "circle-alert"),
        ]:
            message = Message(level, "Hello")
            self.assertEqual(
                (message_kind(message), message_icon(message)), (kind, name)
            )

    def test_checks(self):
        config = {
            "ICONS": {"shop": "stoer"},
            "SIDEBAR": [{"items": [{"label": "A", "url": "/", "icon": "nope"}]}],
        }
        with override_settings(BACKROOM=config):
            problems = check_settings(None)
        self.assertEqual([p.id for p in problems], ["backroom.W005"] * 2)
        with mock.patch.object(ProductAdmin, "icon", "nope", create=True):
            self.assertIn("backroom.W005", {p.id for p in check_model_admins(None)})


class IconPageTests(TestCase):
    def test_sidebar_and_home_page(self):
        self.client.force_login(User.objects.create_superuser("root"))
        own = '<circle cx="7"/>'
        config = {"ICONS": {"auth.Group": own}}
        with override_settings(BACKROOM=config):
            page = self.client.get("/admin/")
        self.assertIn(Group, admin.site._registry)
        self.assertContains(page, own, count=2)
