"""Stored values that a control doesn't offer any more. They're shown, not lost."""

from shop.admin import OrderAdmin, ProductAdmin, SupplierAdmin
from shop.models import Customer, Order, Supplier, Tag

from .test_forms import patch_admin
from .test_views import AdminTestCase


def only_new(model_admin, db_field, request, **kwargs):
    """A project's own rule for what may be chosen."""
    if db_field.name in ("supplier", "category", "tags"):
        kwargs["queryset"] = db_field.remote_field.model.objects.filter(
            name__startswith="New"
        )
    method = (
        "formfield_for_manytomany"
        if db_field.many_to_many
        else ("formfield_for_foreignkey")
    )
    return getattr(super(ProductAdmin, model_admin), method)(
        db_field, request, **kwargs
    )


class OldValueTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Old mill")
        self.tag = Tag.objects.create(name="Old tag")
        self.product.supplier = self.supplier
        self.product.save()
        self.product.tags.set([self.tag])
        self.url = f"/admin/shop/product/{self.product.pk}/change/"
        self.rules = {
            "formfield_for_foreignkey": only_new,
            "formfield_for_manytomany": only_new,
        }

    def selected(self, name, prefix=None):
        """The chosen options of a control."""
        form = self.client.get(self.url).context["form"]
        return self.chosen(form[name])

    def chosen(self, bound):
        widget = getattr(bound.field.widget, "widget", bound.field.widget)
        value = widget.format_value(bound.value())
        return [
            (str(option["value"]), str(option["label"]))
            for _, options, _ in widget.optgroups(bound.html_name, value)
            for option in options
            if option["selected"] and option["value"] != ""
        ]

    def test_related_objects(self):
        for case in (
            {},
            {"autocomplete_fields": [], "filter_horizontal": []},
            {"autocomplete_fields": ["supplier", "tags"], "filter_horizontal": []},
            {"autocomplete_fields": [], "radio_fields": {"supplier": 1}},
        ):
            with self.subTest(case):
                patch_admin(self, ProductAdmin, **self.rules, **case)
                self.assertEqual(
                    self.selected("supplier"), [(str(self.supplier.pk), "Old mill")]
                )
                self.assertEqual(self.selected("tags"), [(str(self.tag.pk), "Old tag")])

    def test_saving_is_refused(self):
        patch_admin(self, ProductAdmin, **self.rules)
        response = self.client.post(
            self.url,
            {"name": "x", "supplier": self.supplier.pk, "tags": self.tag.pk},
        )
        self.assertEqual(response.status_code, 422)
        form = response.context["form"]
        self.assertIn("supplier", form.errors)
        self.assertIn("tags", form.errors)
        self.assertEqual(
            self.chosen(form["supplier"]), [(str(self.supplier.pk), "Old mill")]
        )

    def test_only_a_number_without_the_right_to_view_it(self):
        patch_admin(self, ProductAdmin, **self.rules)
        self.login_with("view_product", "change_product")
        pk = str(self.supplier.pk)
        self.assertEqual(self.selected("supplier"), [(pk, pk)])

    def test_only_a_number_if_the_related_admin_hides_it(self):
        patch_admin(self, ProductAdmin, **self.rules)
        patch_admin(
            self, SupplierAdmin, get_queryset=lambda *args: Supplier.objects.none()
        )
        pk = str(self.supplier.pk)
        self.assertEqual(self.selected("supplier"), [(pk, pk)])

    def test_choices(self):
        order = Order.objects.create(
            customer=Customer.objects.create(company="Corner"), status="lost"
        )
        self.url = f"/admin/shop/order/{order.pk}/change/"
        self.assertEqual(self.selected("status"), [("lost", "lost")])

    def test_in_an_editable_list(self):
        Order.objects.create(
            customer=Customer.objects.create(company="Corner"), status="lost"
        )
        patch_admin(
            self, OrderAdmin, list_editable=["status"], list_display=["pk", "status"]
        )
        formset = self.client.get("/admin/shop/order/").context["formset"]
        self.assertEqual(self.chosen(formset.forms[0]["status"]), [("lost", "lost")])

    def test_a_new_object_has_nothing_stored(self):
        patch_admin(self, ProductAdmin, **self.rules)
        self.url = f"/admin/shop/product/add/?supplier={self.supplier.pk}"
        self.assertEqual(self.selected("supplier"), [])
