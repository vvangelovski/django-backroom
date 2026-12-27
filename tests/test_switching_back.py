"""
Django's admin and ours, side by side and one after the other, on the same data. Whoever tries
ours has to be able to go back and find everything they saved.
"""

from unittest import mock

from django import forms
from django.apps import apps
from django.contrib import admin
from django.contrib.admin import widgets
from django.test import override_settings
from django.urls import path
from shop.admin import ProductAdmin
from shop.models import Customer, Order, OrderLine, Product

from backroom import site_urls

from .round_trips import filled_in, with_changes
from .test_views import AdminTestCase


class SideBySide:
    """Built on first use, as the site's models are registered by then."""

    def __init__(self):
        self.urlpatterns = [
            path("admin/", admin.site.urls),
            path("new-admin/", site_urls(admin.site, name="new_admin")),
        ]


class OwnWidgets(forms.ModelForm):
    """The usual recipe for one's own form: it names the site, long before there are two."""

    supplier = forms.IntegerField(
        widget=widgets.ForeignKeyRawIdWidget(
            Product._meta.get_field("supplier").remote_field, admin.site
        )
    )
    category = forms.IntegerField(
        widget=widgets.RelatedFieldWidgetWrapper(
            forms.Select(),
            Product._meta.get_field("category").remote_field,
            admin.site,
            can_add_related=True,
        )
    )


class SwitchingBackTests(AdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.order = Order.objects.create(
            customer=Customer.objects.create(company="Bistro Lumen")
        )
        cls.line = OrderLine.objects.create(
            order=cls.order, product=cls.product, unit_price="4.50", quantity=2
        )

    def setUp(self):
        super().setUp()
        override = override_settings(ROOT_URLCONF=SideBySide())
        override.enable()
        self.addCleanup(override.disable)

    def address(self, root):
        return f"/{root}/shop/order/{self.order.pk}/change/"

    def post(self, root, data, changes):
        data = with_changes(data, {**changes, "_save": "1"})
        return self.client.post(self.address(root), data)

    def test_saved_in_ours_and_opened_in_djangos(self):
        data = filled_in(self.client.get(self.address("new-admin")))
        changes = {"status": "shipped", "lines-0-quantity": "7"}
        with override_settings(BACKROOM={"HISTORY_VALUES": True}):
            response = self.post("new-admin", data, changes)
        self.assertRedirects(response, "/new-admin/shop/order/")
        page = self.client.get(self.address("admin"))
        self.assertTemplateUsed(page, "admin/change_form.html")
        data = filled_in(page)
        self.assertEqual(data["status"], ["shipped"])
        self.assertEqual(data["lines-0-quantity"], ["7"])
        response = self.post("admin", data, {"lines-0-quantity": "8"})
        self.assertRedirects(response, "/admin/shop/order/")
        self.line.refresh_from_db()
        self.assertEqual(self.line.quantity, 8)
        # The old and new values that we keep in the log are no trouble to Django.
        history = self.client.get(f"/admin/shop/order/{self.order.pk}/history/")
        self.assertContains(history, "for order line")

    def test_a_form_that_was_open_during_the_switch_saves_once(self):
        for quantity, (opened, sent) in enumerate(
            (("admin", "new-admin"), ("new-admin", "admin")), 10
        ):
            with self.subTest(opened=opened):
                data = filled_in(self.client.get(self.address(opened)))
                response = self.post(sent, data, {"lines-0-quantity": str(quantity)})
                self.assertRedirects(response, f"/{sent}/shop/order/")
                self.assertEqual(self.order.lines.get().quantity, quantity)

    def test_our_tables_have_no_ties_to_the_projects(self):
        """So they can stay behind when the package goes, and nothing trips over them."""
        for model in apps.get_app_config("backroom").get_models():
            relations = [f.name for f in model._meta.get_fields() if f.is_relation]
            self.assertEqual(relations, [], model)

    def test_widgets_that_name_the_site_stay_at_the_trial_address(self):
        with mock.patch.multiple(
            ProductAdmin, form=OwnWidgets, autocomplete_fields=(), raw_id_fields=()
        ), override_settings(ROOT_URLCONF=SideBySide()):
            page = self.client.get(f"/new-admin/shop/product/{self.product.pk}/change/")
        # A pop-up of Django's can't answer the page that it opens in here.
        self.assertContains(page, "/new-admin/shop/supplier/?")
        self.assertContains(page, "/new-admin/shop/category/add/?")
        self.assertNotContains(page, '"/admin/')
