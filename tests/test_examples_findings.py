"""Faults that came up while people tried the example projects."""

from unittest import mock

from shop.admin import ProductAdmin
from shop.models import Customer, Order, Product

from backroom.display import text_of

from .test_views import AdminTestCase


class ProtectedTests(AdminTestCase):
    """What a project's own ``get_deleted_objects()`` protects isn't deleted."""

    def setUp(self):
        super().setUp()

        def protect(model_admin, objs, request):
            return ["Fig jam"], {"products": 1}, set(), ["Still in the window"]

        patch = mock.patch.object(ProductAdmin, "get_deleted_objects", protect)
        patch.start()
        self.addCleanup(patch.stop)

    def test_one(self):
        address = f"/admin/shop/product/{self.product.pk}/delete/"
        self.assertContains(self.client.get(address), "Still in the window")
        response = self.client.post(address, {"post": "yes"})
        self.assertEqual(response.status_code, 422)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_several(self):
        data = {"action": "delete_selected", "_selected_action": self.product.pk}
        # Also if someone confirms it all the same.
        for more in ({}, {"post": "yes"}):
            response = self.client.post("/admin/shop/product/", {**data, **more})
            self.assertContains(response, "Still in the window")
            self.assertNotContains(response, "Yes, I’m sure")
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())


class RichTextTests(AdminTestCase):
    def test_reads_as_text_when_it_cannot_be_changed(self):
        self.product.description = (
            "<h2>Fig &amp; nut</h2><ul><li>One</li><li>Two</li></ul>"
        )
        self.product.save()
        address = f"/admin/shop/product/{self.product.pk}/change/"
        with mock.patch.object(
            ProductAdmin, "has_change_permission", return_value=False
        ):
            self.assertContains(self.client.get(address), "Fig &amp; nut\nOne\nTwo")

    def test_text_of(self):
        for html, text in [
            ("<div>One<br>two</div><div>three</div>", "One\ntwo\nthree"),
            ("<p>a\n b</p>", "a b"),
            ("Typed before\nthere was an editor, 1 < 2", None),
            ("<script>alert(1)</script>&lt;b&gt;", "alert(1)<b>"),
        ]:
            self.assertEqual(text_of(html), html if text is None else text)


class InlineMistakeTests(AdminTestCase):
    def test_the_list_of_mistakes_names_the_inline(self):
        order = Order.objects.create(customer=Customer.objects.create(company="Corner"))
        response = self.client.post(
            f"/admin/shop/order/{order.pk}/change/",
            {
                "customer": order.customer_id,
                "status": "open",
                "ordered": "2026-12-01",
                "lines-TOTAL_FORMS": 0,
                "lines-INITIAL_FORMS": 0,
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.context["problems"], [("Order lines", "lines-group")])
