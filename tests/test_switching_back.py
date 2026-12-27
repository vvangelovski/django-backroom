"""
Django's admin and ours, side by side and one after the other, on the same data. Whoever tries
ours has to be able to go back and find everything they saved.
"""

from contextlib import contextmanager
from unittest import mock

from django import forms
from django.apps import apps
from django.contrib import admin
from django.contrib.admin import widgets
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_delete, post_save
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


@contextmanager
def writes_of(*models):
    """
    Every row of these that's saved or deleted meanwhile, as ``(what, model, key)``. Two
    saves of the same values leave the same database behind, but they're two entries here.
    """
    found = []

    def saved(sender, instance, created, **kwargs):
        found.append(("added" if created else "changed", sender, instance.pk))

    def deleted(sender, instance, **kwargs):
        found.append(("deleted", sender, instance.pk))

    try:
        for model in models:
            post_save.connect(saved, sender=model)
            post_delete.connect(deleted, sender=model)
        yield found
    finally:
        for model in models:
            post_save.disconnect(saved, sender=model)
            post_delete.disconnect(deleted, sender=model)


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

    def logged(self, order, action):
        """How often the change log says that this user did this to the order."""
        return LogEntry.objects.filter(
            user=self.superuser,
            content_type=ContentType.objects.get_for_model(Order),
            object_id=str(order.pk),
            action_flag=action,
        ).count()

    def test_a_form_that_was_open_during_the_switch_saves_once(self):
        for quantity, (opened, sent) in enumerate(
            (("admin", "new-admin"), ("new-admin", "admin")), 10
        ):
            with self.subTest(opened=opened):
                log_before = self.logged(self.order, CHANGE)
                data = filled_in(self.client.get(self.address(opened)))
                self.assertNotEqual(data["lines-0-quantity"], [str(quantity)])
                with writes_of(OrderLine) as writes:
                    response = self.post(
                        sent, data, {"lines-0-quantity": str(quantity)}
                    )
                self.assertRedirects(response, f"/{sent}/shop/order/")
                line = self.order.lines.get()
                self.assertEqual((line.pk, line.quantity), (self.line.pk, quantity))
                self.assertEqual(writes, [("changed", OrderLine, self.line.pk)])
                self.assertEqual(self.logged(self.order, CHANGE), log_before + 1)

    def test_an_add_form_that_was_open_during_the_switch_adds_once(self):
        other = Product.objects.create(
            name="Rye bread", category=self.category, unit_price="3.20"
        )
        for opened, sent in (("admin", "new-admin"), ("new-admin", "admin")):
            with self.subTest(opened=opened):
                orders, lines = Order.objects.count(), OrderLine.objects.count()
                marker = f"Opened in {opened}, sent to {sent}"
                data = filled_in(self.client.get(f"/{opened}/shop/order/add/"))
                changes = {
                    "customer": str(self.order.customer_id),
                    # The shop only keeps a reason with some of the statuses.
                    "status": Order.Status.CANCELLED,
                    "reason": marker,
                    "lines-TOTAL_FORMS": "2",
                    "_save": "1",
                }
                for row, (product, quantity) in enumerate(
                    ((self.product, 3), (other, 5))
                ):
                    changes[f"lines-{row}-product"] = str(product.pk)
                    changes[f"lines-{row}-unit_price"] = "4.50"
                    changes[f"lines-{row}-quantity"] = str(quantity)
                    changes[f"lines-{row}-position"] = str(row)
                with writes_of(Order, OrderLine) as writes:
                    response = self.client.post(
                        f"/{sent}/shop/order/add/", with_changes(data, changes)
                    )
                self.assertRedirects(response, f"/{sent}/shop/order/")
                order = Order.objects.get(reason=marker)
                self.assertEqual(order.customer_id, self.order.customer_id)
                added = list(order.lines.order_by("position"))
                self.assertEqual(
                    [(line.product_id, line.quantity) for line in added],
                    [(self.product.pk, 3), (other.pk, 5)],
                )
                self.assertEqual(
                    writes,
                    [("added", Order, order.pk)]
                    + [("added", OrderLine, line.pk) for line in added],
                )
                self.assertEqual(Order.objects.count(), orders + 1)
                self.assertEqual(OrderLine.objects.count(), lines + 2)
                self.assertEqual(self.logged(order, ADDITION), 1)
                self.assertEqual(self.logged(order, CHANGE), 0)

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
