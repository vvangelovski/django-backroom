"""Uploaded files must not run as part of the admin."""

from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import override_settings
from shop.models import Category, Product

from .browser import BrowserTestCase

UPLOAD = "<!doctype html><title>Uploaded</title><body><h1>Uploaded</h1>"


class UploadTests(BrowserTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "page.html").write_text(UPLOAD)
        media = override_settings(MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)
        category = Category.objects.create(name="Drinks", slug="drinks")
        Product.objects.create(
            name="Tea", category=category, unit_price=1, image="page.html"
        )
        super().setUp()

    def assertLoadedInFull(self, link):
        self.page.evaluate("window.isAdmin = true")
        link.click()
        self.expect(self.heading("Uploaded")).to_be_visible()
        self.assertFalse(self.page.evaluate("Boolean(window.isAdmin)"))

    def add_link(self, address):
        """As a column of a project's own would have it."""
        self.page.evaluate(
            """address => {
              const link = document.createElement("a");
              link.href = address;
              link.textContent = "Own link";
              document.querySelector("main").prepend(link);
            }""",
            address,
        )
        return self.page.get_by_role("link", name="Own link")

    def test_link_of_the_projects_own(self):
        self.page.goto("/admin/shop/product/")
        self.assertLoadedInFull(self.add_link("/media/page.html"))

    def test_file_below_the_admins_address(self):
        self.page.goto("/admin/shop/product/")
        self.page.evaluate("document.querySelector('[name=turbo-root]').remove()")
        self.assertLoadedInFull(self.add_link("/media/page.html"))

    def test_pages_of_the_admin_do_not_load_in_full(self):
        self.page.goto("/admin/shop/product/")
        self.page.evaluate("window.isAdmin = true")
        self.page.get_by_role("link", name="Tea").click()
        self.expect(self.heading("Tea")).to_be_visible()
        self.page.get_by_label("Name").fill("Coffee")
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(
            self.page.get_by_role("cell", name="Coffee", exact=True)
        ).to_be_visible()
        self.assertTrue(self.page.evaluate("window.isAdmin"))
