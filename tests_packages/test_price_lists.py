"""The recipe in docs/guides/price-lists.md, as it's written there."""

import re
from io import BytesIO
from pathlib import Path
from unittest import mock, skipUnless

from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from library.admin import BookAdmin
from library.models import Book, Product, Supplier
from openpyxl import Workbook

from tests_packages.test_packages import PackageTestCase, import_export_4

GUIDE = Path(__file__).parent.parent / "docs/guides/price-lists.md"
HEADINGS = ["Art. No.", "Product", "Net EUR"]


def recipe():
    code = "\n".join(re.findall(r"```python\n(.*?)```", GUIDE.read_text("utf-8"), re.S))
    names = {"__name__": "library.recipe", "__package__": "library"}
    with mock.patch.object(admin, "register", lambda model: lambda cls: cls):
        exec(code, names)
    return names


@skipUnless(import_export_4, "The recipe is for django-import-export 4")
class PriceListTests(PackageTestCase):
    url = "/admin/library/book/"

    def setUp(self):
        super().setUp()
        self.names = recipe()
        nordlys = Supplier.objects.create(name="Nordlys")
        other = Supplier.objects.create(name="Other")
        for supplier in (nordlys, other):
            for code, name in [("001200", "Tea"), ("007185", "Jam"), ("000017", "Rye")]:
                supplier.product_set.create(code=code, name=name, price=5)
        # The pages of a class that is there, with the recipe's resource.
        recipes = [self.names["NordlysPriceList"], self.names["NordlysPrices"]]
        recipes.append(self.names["OurProducts"])
        patches = [
            mock.patch.object(BookAdmin, "resource_classes", recipes),
            mock.patch.object(admin.site._registry[Book], "model", Product),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def send(self, rows, resource="0"):
        book, file = Workbook(), BytesIO()
        for row in rows:
            book.active.append(row)
        book.save(file)
        upload = SimpleUploadedFile("prices.xlsx", file.getvalue())
        formats = [f().get_title() for f in BookAdmin(Book, admin.site).formats]
        return self.client.post(
            f"{self.url}import/",
            {
                "resource": resource,
                "format": str(formats.index("xlsx")),
                "import_file": upload,
            },
        )

    def prices(self, supplier="Nordlys"):
        found = Product.objects.filter(supplier__name=supplier)
        return {code: str(price) for code, price in found.values_list("code", "price")}

    def test_a_list_with_titles_text_and_lost_zeros(self):
        page = self.send(
            [
                ["Price list, January"],
                [],
                HEADINGS,
                ["DRINKS"],
                ["001200", "Tea", "1.249,00"],
                [7185, "Jam", 6.5],
                [17, "Rye", "12,50"],
                ["090010", "Crisps", 3],
                ["Prices without VAT."],
            ]
        )
        self.assertOurs(page)
        self.assertEqual(self.prices()["001200"], "5.00")
        form = page.context["confirm_form"]
        self.client.post(f"{self.url}process_import/", form.initial)
        new = {"001200": "1249.00", "007185": "6.50", "000017": "12.50"}
        self.assertEqual(self.prices(), {**new, "090010": "3.00"})
        self.assertEqual(set(self.prices("Other").values()), {"5.00"})

    def test_a_missing_column_is_refused_by_name(self):
        page = self.send([["Art. No.", "Product", "Price"], ["001200", "Tea", 6]])
        self.assertContains(page, "No column found for: price.")
        self.assertNotIn("confirm_form", page.context)

    def test_mistakes_are_listed_together(self):
        page = self.send(
            [
                HEADINGS,
                ["001200", "Tea", 6],
                [1200, "Tea", 7],
                ["007185", "Jam", None],
                ["000017", "Rye", "on request"],
                ["000018", "Oats", "1.180"],
                [None, "Nuts", 4],
            ]
        )
        self.assertContains(page, "in the file more than once", 2)
        self.assertContains(page, "There is no price.")
        self.assertContains(page, "“on request” isn’t a price")
        self.assertContains(page, "“1.180” isn’t a price")
        self.assertContains(page, "There is no code.")
        self.assertEqual(set(self.prices().values()), {"5.00"})

    def test_only_prices(self):
        page = self.send([HEADINGS, ["001201", "Tee", 6]], resource="1")
        self.assertContains(page, "We don’t have this product yet.")

    def test_an_export_brings_the_prices_back(self):
        export = self.names["OurProducts"]().export()
        Product.objects.update(price=9)
        page = self.send([export.headers, *export], resource="2")
        form = page.context["confirm_form"]
        self.client.post(f"{self.url}process_import/", form.initial)
        self.assertEqual(set(self.prices().values()), {"5.00"})
