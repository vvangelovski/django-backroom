import datetime
import re
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth.models import Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, modify_settings, override_settings
from django.urls import reverse
from PIL import Image
from shop.models import Category, Product, Supplier, Tag

from . import since


class AdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser("root", password="pw")
        cls.supplier = Supplier.objects.create(name="Harbour <& Pine>")
        cls.category = Category.objects.create(name="Drinks")
        cls.tag = Tag.objects.create(name="Organic")
        cls.other_tag = Tag.objects.create(name="Vegan")
        cls.product = Product.objects.create(
            name="Mountain tea",
            category=cls.category,
            supplier=cls.supplier,
            unit_price="4.50",
            units_in_stock=3,
            available_from=datetime.date(2026, 11, 1),
            offer_ends=datetime.datetime(
                2026, 11, 30, 9, 30, tzinfo=datetime.timezone.utc
            ),
        )
        cls.product.tags.add(cls.tag)

    def setUp(self):
        self.client.force_login(self.superuser)

    def login_with(self, *codenames):
        user = User.objects.create_user("limited", password="pw", is_staff=True)
        user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
        self.client.force_login(user)

    def assertOwnPage(self, response, status=200):
        """The page rendered without any of Django's admin templates or assets."""
        self.assertEqual(response.status_code, status)
        names = [t.name for t in response.templates if t.name]
        self.assertIn("backroom/base.html", names)
        self.assertEqual([n for n in names if n.startswith("admin/")], [])
        assets = re.findall(r'(?:src|href)="(/static/[^"]*)"', response.text)
        self.assertTrue(assets)
        for asset in assets:
            self.assertTrue(
                asset.startswith(("/static/backroom/", "/static/shop/")), asset
            )

    def product_data(self, **changes):
        return {
            "name": "Plum juice",
            "category": self.category.pk,
            "supplier": "",
            "tags": [self.tag.pk],
            "status": "draft",
            "unit_price": "3.20",
            "units_in_stock": "",
            "available_from": "2026-12-01",
            "offer_ends_0": "2026-12-24",
            "offer_ends_1": "18:00:00",
            "description": "",
            **changes,
        }


class LoginTests(AdminTestCase):
    def setUp(self):
        self.login_url = "/admin/login/"

    def test_anonymous_is_sent_to_our_login(self):
        response = self.client.get("/admin/shop/product/?p=2")
        self.assertRedirects(
            response, "/admin/login/?next=/admin/shop/product/%3Fp%3D2"
        )

    def test_login_page(self):
        self.assertOwnPage(self.client.get(self.login_url))

    def test_login_and_next(self):
        response = self.client.post(
            self.login_url,
            {"username": "root", "password": "pw", "next": "/admin/shop/product/"},
        )
        self.assertRedirects(response, "/admin/shop/product/")

    def test_next_cannot_leave_the_site(self):
        response = self.client.post(
            f"{self.login_url}?next=https://evil.example/",
            {
                "username": "root",
                "password": "pw",
                "next": "https://evil.example/",
            },
        )
        self.assertNotIn("evil.example", response["Location"])

    def test_wrong_password(self):
        response = self.client.post(
            self.login_url, {"username": "root", "password": "no"}
        )
        self.assertOwnPage(response, status=422)
        self.assertContains(response, "Please enter the correct", status_code=422)

    def test_non_staff_is_refused(self):
        User.objects.create_user("visitor", password="pw")
        response = self.client.post(
            self.login_url, {"username": "visitor", "password": "pw"}
        )
        # Not whether the password was right, which would help someone guess it.
        self.assertContains(response, "Please enter the correct", status_code=422)
        self.client.login(username="visitor", password="pw")
        response = self.client.get("/admin/", follow=True)
        self.assertContains(response, "not authorized")

    def test_logout_needs_post(self):
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get("/admin/logout/").status_code, 405)
        self.assertRedirects(self.client.post("/admin/logout/"), self.login_url)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    @since(5, 1)
    @override_settings(LOGIN_URL="/public-login/")
    @modify_settings(
        MIDDLEWARE={"append": "django.contrib.auth.middleware.LoginRequiredMiddleware"}
    )
    def test_with_login_required_middleware(self):
        self.assertEqual(self.client.get(self.login_url).status_code, 200)
        response = self.client.get("/admin/")
        self.assertRedirects(response, "/admin/login/?next=/admin/")


class IndexTests(AdminTestCase):
    def test_lists_models(self):
        response = self.client.get("/admin/")
        self.assertOwnPage(response)
        self.assertContains(response, 'href="/admin/shop/product/"')
        self.assertNotContains(response, "/django-admin/shop/")

    def test_app_page(self):
        self.assertOwnPage(self.client.get("/admin/shop/"))
        self.assertEqual(self.client.get("/admin/missing/").status_code, 404)

    def test_hides_models_without_permission(self):
        self.login_with("view_supplier")
        response = self.client.get("/admin/")
        self.assertContains(response, "/admin/shop/supplier/")
        self.assertNotContains(response, "/admin/shop/product/")


class ListTests(AdminTestCase):
    def test_columns(self):
        response = self.client.get("/admin/shop/product/")
        self.assertOwnPage(response)
        self.assertContains(response, "Mountain tea")
        self.assertContains(response, "Harbour &lt;&amp; Pine&gt;")
        self.assertContains(response, "Needs restock")
        self.assertContains(response, "Nov. 1, 2026")
        self.assertContains(response, f"/admin/shop/product/{self.product.pk}/change/")

    def test_every_registered_model(self):
        for url in ["auth/user", "auth/group", "shop/supplier", "shop/tag"]:
            with self.subTest(url):
                self.assertOwnPage(self.client.get(f"/admin/{url}/"))
                self.assertOwnPage(self.client.get(f"/admin/{url}/add/"))

    def test_pagination(self):
        Product.objects.bulk_create(
            Product(name=f"Product {n:02}", category=self.category, unit_price=1)
            for n in range(25)
        )
        first = self.client.get("/admin/shop/product/")
        self.assertContains(first, 'rel="next"')
        self.assertNotContains(first, "Product 24")
        second = self.client.get("/admin/shop/product/?p=2")
        self.assertContains(second, "Product 24")
        self.assertContains(second, 'rel="prev"')
        self.assertNotContains(second, 'rel="next"')

    def test_bad_filter_redirects(self):
        response = self.client.get("/admin/shop/product/?units_in_stock__exact=abc")
        self.assertRedirects(response, "/admin/shop/product/?e=1")

    def test_requires_permission(self):
        self.login_with("view_supplier")
        self.assertEqual(self.client.get("/admin/shop/product/").status_code, 403)


class FormTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/admin/shop/product/{self.product.pk}/change/"

    def test_shows_current_values_in_our_widgets(self):
        response = self.client.get(self.url)
        self.assertOwnPage(response)
        self.assertContains(
            response, 'type="date" name="available_from" value="2026-11-01"'
        )
        self.assertContains(response, 'type="time" name="offer_ends_1"')
        for leftover in ["vTextField", "selectfilter", "admin-autocomplete"]:
            self.assertNotContains(response, leftover)

    def test_resubmitting_the_page_unchanged_changes_nothing(self):
        before = Product.objects.filter(pk=self.product.pk).values().get()
        form = self.client.get(self.url).context["form"]
        data = {}
        for bound in form:
            widget = bound.field.widget
            value = bound.value()
            if hasattr(widget, "decompress"):
                for index, part in enumerate(widget.decompress(value)):
                    text = widget.widgets[index].format_value(part)
                    data[f"{bound.html_name}_{index}"] = text or ""
            elif isinstance(value, bool):
                if value:
                    data[bound.html_name] = "on"
            elif isinstance(value, list):
                data[bound.html_name] = [getattr(v, "pk", v) for v in value]
            else:
                data[bound.html_name] = widget.format_value(value) or ""
        response = self.client.post(self.url, data)
        self.assertRedirects(response, "/admin/shop/product/")
        after = Product.objects.filter(pk=self.product.pk).values().get()
        self.assertEqual(after, before)
        self.assertEqual(list(self.product.tags.all()), [self.tag])
        self.assertEqual(
            LogEntry.objects.get().get_change_message(), "No fields changed."
        )

    def test_add(self):
        response = self.client.post("/admin/shop/product/add/", self.product_data())
        self.assertRedirects(response, "/admin/shop/product/")
        product = Product.objects.get(name="Plum juice")
        self.assertEqual(product.available_from, datetime.date(2026, 12, 1))
        self.assertEqual(list(product.tags.all()), [self.tag])
        self.assertEqual(LogEntry.objects.get().action_flag, ADDITION)

    def test_change(self):
        response = self.client.post(
            self.url,
            self.product_data(
                supplier=self.supplier.pk, tags=[self.tag.pk, self.other_tag.pk]
            ),
            follow=True,
        )
        self.assertContains(response, "was changed successfully")
        self.assertNotContains(response, "/django-admin/shop/")
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Plum juice")
        self.assertEqual(self.product.supplier, self.supplier)
        self.assertEqual(self.product.tags.count(), 2)
        self.assertEqual(LogEntry.objects.get().action_flag, CHANGE)

    def test_image_upload(self):
        png = BytesIO()
        Image.new("RGB", (2, 2)).save(png, "PNG")
        image = SimpleUploadedFile("tea.png", png.getvalue(), "image/png")
        with TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            self.assertContains(self.client.get(self.url), "multipart/form-data")
            self.client.post(self.url, self.product_data(image=image))
            self.product.refresh_from_db()
            self.assertEqual(self.product.image.name, "products/tea.png")

    def test_continue_and_add_another(self):
        response = self.client.post(self.url, self.product_data(_continue="1"))
        self.assertRedirects(response, self.url)
        response = self.client.post(
            "/admin/shop/product/add/", self.product_data(_addanother="1")
        )
        self.assertRedirects(response, "/admin/shop/product/add/")

    def test_saving_returns_to_the_same_list_page(self):
        response = self.client.get("/admin/shop/product/?status__exact=draft")
        link = re.search(r'href="([^"]*/change/\?[^"]*)"', response.text)[1]
        response = self.client.post(link, self.product_data())
        self.assertRedirects(response, "/admin/shop/product/?status__exact=draft")

    def test_errors(self):
        response = self.client.post(
            self.url, self.product_data(name="", supplier="999", available_from="nope")
        )
        self.assertOwnPage(response, status=422)
        self.assertEqual(
            set(response.context["form"].errors), {"name", "supplier", "available_from"}
        )
        self.assertContains(response, "Mountain tea", status_code=422)

    def test_view_only(self):
        self.login_with("view_product")
        response = self.client.get(self.url)
        self.assertOwnPage(response)
        self.assertContains(response, "Mountain tea")
        self.assertNotContains(response, 'name="_save"')
        self.assertEqual(
            self.client.post(self.url, self.product_data()).status_code, 403
        )
        self.assertEqual(self.client.get("/admin/shop/product/add/").status_code, 403)

    def test_missing_object(self):
        response = self.client.get("/admin/shop/product/9999/change/")
        self.assertRedirects(response, "/admin/")

    def test_csrf_is_enforced(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        self.assertEqual(client.post(self.url, self.product_data()).status_code, 403)

    def test_user_admin(self):
        url = f"/admin/auth/user/{self.superuser.pk}/change/"
        response = self.client.get(url)
        self.assertOwnPage(response)
        self.assertNotContains(response, self.superuser.password)
        response = self.client.post(
            "/admin/auth/user/add/",
            {
                "username": "new",
                "usable_password": "true",
                "password1": "s3cret-pass-1",
                "password2": "s3cret-pass-1",
            },
        )
        user = User.objects.get(username="new")
        self.assertRedirects(response, f"/admin/auth/user/{user.pk}/change/")
        self.assertTrue(user.check_password("s3cret-pass-1"))


@override_settings(ROOT_URLCONF="tests.urls_replacing")
class ReplacingTests(AdminTestCase):
    def test_existing_url_names_resolve_to_us(self):
        url = reverse("admin:shop_product_change", args=[self.product.pk])
        self.assertOwnPage(self.client.get(url))
        self.assertOwnPage(self.client.get(reverse("admin:index")))
