"""The server's side of lost logins, and of input that could mean two things."""

from django.test import Client
from shop.models import Category, Customer, Order, Product

from .test_views import AdminTestCase


class LoggedOutTests(AdminTestCase):
    def test_session(self):
        response = self.client.get("/admin/session/")
        self.assertTrue(response.json()["token"])
        self.assertEqual(Client().get("/admin/session/").status_code, 401)

    def test_a_form_asks_at_its_own_address(self):
        asks = {"x-backroom-check": "1"}
        page = "/admin/shop/category/add/"
        response = self.client.get(page, headers=asks)
        self.assertTrue(response.json()["token"])
        self.assertEqual(response["X-Backroom-Check"], "1")
        self.assertRedirects(
            Client().get(page, headers=asks),
            f"/admin/login/?next={page}",
            fetch_redirect_response=False,
        )

    def test_a_lost_post_leads_back_to_the_page_it_came_from(self):
        page = "/admin/shop/order/?status__exact=open"
        for referer, target in [
            (f"http://testserver{page}", page),
            ("https://example.com/", "/admin/"),
            ("", "/admin/"),
        ]:
            response = Client().post(
                "/admin/shop/order/row-action/mark_shipped/1/",
                headers={"referer": referer},
                follow=True,
            )
            self.assertContains(response, "nothing was saved")
            self.assertTrue(response.context["next"].endswith(target))

    def test_an_action_says_when_it_is_done(self):
        order = Order.objects.create(customer=Customer.objects.create(company="A"))
        address = f"/admin/shop/order/row-action/mark_shipped/{order.pk}/"
        self.assertIn("backroom_done", self.client.post(address).cookies)


class AmbiguousInputTests(AdminTestCase):
    def test_thousands_in_a_whole_number(self):
        for text in ["10.000", "10,000"]:
            response = self.client.post(
                "/admin/shop/product/add/", {"name": "Tea", "units_in_stock": text}
            )
            self.assertIn("units_in_stock", response.context["form"].errors)

    def test_thousands_in_a_range(self):
        for name, text, is_fine in [
            ("unit_price", "1.250", False),
            ("unit_price", "1.25", True),
        ]:
            response = self.client.get(f"/admin/shop/product/?{name}__gte={text}")
            errors = list(response.context["list"].filter_errors)
            self.assertEqual(not errors, is_fine)

    def test_two_of_the_same_name(self):
        for name in ["Anna", "Anna", "Bob"]:
            Customer.objects.create(company=name)
        response = self.client.get(
            "/admin/autocomplete/",
            {"app_label": "shop", "model_name": "order", "field_name": "customer"},
        )
        names = {item["text"] for item in response.json()["results"]}
        first, second = Customer.objects.filter(company="Anna")
        self.assertEqual(names, {f"Anna (#{first.pk})", f"Anna (#{second.pk})", "Bob"})

    def test_the_tab_says_which_one(self):
        category = Category.objects.create(name="Condiments", slug="condiments")
        product = Product.objects.create(name="Ajvar", unit_price=1, category=category)
        page = f"/admin/shop/product/{product.pk}/change/"
        self.assertContains(self.client.get(page), "<title>Change product: Ajvar |")
