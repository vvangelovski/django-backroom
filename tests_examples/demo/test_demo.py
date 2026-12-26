import re

from demo.stats import report
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from shop.models import Order, Photo, Product, Supplier

from tests_examples import ExampleTestCase


# The names of the files with their checksums are made when the container is.
@override_settings(
    ALLOWED_HOSTS=["demo.example.ts.net"],
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class DemoTests(ExampleTestCase):
    seed = "seed_shop"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("create_demo_user")

    def setUp(self):
        # As the tunnel sends it.
        self.client.defaults.update(
            HTTP_HOST="localhost",
            HTTP_X_FORWARDED_HOST="demo.example.ts.net",
            HTTP_X_FORWARDED_PROTO="https",
        )

    def url(self, *args):
        """In Backroom. Without a hint, Django's admin beside it comes first."""
        return super().url(*args).replace("/django-admin/", "/admin/")

    def log_in_as_told(self):
        """With the name and the password that the page to log in shows."""
        page = self.client.get("/", follow=True)
        self.assertContains(page, "This is a public demo")
        name = re.search(r"<strong>(\w+)</strong>", page.text).group(1)
        return self.client.post(
            "/admin/login/", {"username": name, "password": name, "next": "/admin/"}
        )

    def test_the_page_to_log_in_says_how(self):
        self.assertRedirects(self.log_in_as_told(), "/admin/")
        self.assertContains(self.client.get("/admin/"), "Demo")

    def test_no_other_password_and_no_other_account(self):
        User.objects.create_superuser("root", password="demo")
        for name, password in [("demo", ""), ("demo", "x"), ("root", "demo")]:
            self.client.post("/admin/login/", {"username": name, "password": password})
            self.assertNotIn("_auth_user_id", self.client.session, name)

    def test_djangos_admin_sends_people_to_the_page_that_says_how(self):
        page = self.client.get("/django-admin/", follow=True)
        self.assertContains(page, "This is a public demo")
        self.assertIn("next=%2Fdjango-admin%2F", page.redirect_chain[-1][0])

    def test_nobody_can_change_the_password(self):
        self.log_in_as_told()
        self.assertNotContains(self.client.get("/admin/"), "password_change")
        before = User.objects.get().password
        for site in ["admin", "django-admin"]:
            for old in ["demo", "", before]:
                self.client.post(
                    f"/{site}/password_change/",
                    {
                        "old_password": old,
                        "new_password1": "correct horse battery",
                        "new_password2": "correct horse battery",
                    },
                )
        self.assertEqual(User.objects.get().password, before)

    def test_what_the_account_may_do(self):
        opened = self.open_everything("demo")
        self.assertIn("Order", opened)
        self.assertIn("DeskOrder", opened)
        self.assertNotIn("User", opened)
        self.assertNotIn("Group", opened)
        order = Order.objects.first()
        for site in ["admin", "django-admin"]:
            page = self.client.post(
                f"/{site}/shop/order/{order.pk}/delete/", {"post": "yes"}
            )
            self.assertEqual(page.status_code, 403)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())

    def test_changes_work(self):
        self.log_in("demo")
        product = Product.objects.first()
        address = self.url(Product, "change", product.pk)
        page = self.save(address, name="Changed")
        self.assertEqual(page.status_code, 302, list(get_messages(page.wsgi_request)))
        product.refresh_from_db()
        self.assertEqual(product.name, "Changed")
        self.assertTrue(product.image)

    def test_visits_are_counted(self):
        def visit(address, path="/admin/", **headers):
            headers = {
                "HTTP_X_FORWARDED_FOR": address,
                "HTTP_USER_AGENT": "Mozilla/5.0",
                "HTTP_ACCEPT": "text/html",
                **headers,
            }
            return self.client.get(path, **headers)

        with self.assertLogs("demo.visits") as found:
            visit("192.0.2.1", "/admin/login/", HTTP_REFERER="https://example.com/a?b")
            self.log_in("demo")
            visit("192.0.2.1", HTTP_REFERER="https://demo.example.ts.net/admin/login/")
            visit("192.0.2.1", "/admin/shop/product/?q=secret")
            visit("192.0.2.2")
            visit("192.0.2.3", HTTP_USER_AGENT="Googlebot/2.1")
            # A part of a page, and what a script looks up.
            visit("192.0.2.4", HTTP_TURBO_FRAME="peek")
            visit("192.0.2.4", HTTP_ACCEPT="*/*")
            self.client.logout()
            self.client.post(
                "/admin/login/",
                {"username": "demo", "password": "demo"},
                HTTP_X_FORWARDED_FOR="192.0.2.2",
                HTTP_USER_AGENT="Mozilla/5.0",
            )
        lines = [record.getMessage() for record in found.records]
        self.assertNotIn("192.0.2", "".join(lines))
        self.assertNotIn("secret", "".join(lines))
        text = report(["The example shop is ready.", "3", *lines])
        day = timezone.localdate().isoformat()
        self.assertRegex(text, rf"{day} +2 +1 +4\n")
        self.assertRegex(text, r"1  example\.com\n")
        self.assertNotIn("demo.example.ts.net", text)
        self.assertIn("Not counted: 1 by programs", text)
        self.assertEqual(report([]), "No visits yet.")

    def test_no_uploads(self):
        self.log_in("demo")
        product, supplier = Product.objects.first(), Supplier.objects.first()
        picture, count = product.image.name, Photo.objects.count()
        for model, obj in [(Product, product), (Supplier, supplier)]:
            address = self.url(model, "change", obj.pk)
            self.assertNotContains(self.client.get(address), 'type="file"')
            file = SimpleUploadedFile("mine.jpg", b"x" * 100, "image/jpeg")
            page = self.save(address, image=file, **{"photos-0-picture": file})
            self.assertEqual(dict(page.wsgi_request.FILES), {})
        product.refresh_from_db()
        self.assertEqual(product.image.name, picture)
        self.assertEqual(Photo.objects.count(), count)
