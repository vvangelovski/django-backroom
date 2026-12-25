"""Pictures of the packages' pages. See ``tests/e2e/screenshots.py``."""

from decimal import Decimal

from library.models import Book

from tests.e2e.camera import CameraTestCase

FILE = """id,name,price,published
%s,Emma,14.50,1815-12-23
,Persuasion,12.00,1817-12-20
,Middlemarch,18.00,1871-12-01
"""


class Screenshots(CameraTestCase):
    def test_import(self):
        book = Book.objects.create(name="Emma", price=Decimal("12.50"))
        page = self.page
        page.goto("/admin/library/book/import/")
        page.get_by_label("File to import").set_input_files(
            {
                "name": "books.csv",
                "mimeType": "text/csv",
                "buffer": (FILE % book.pk).encode(),
            }
        )
        page.get_by_role("button", name="Continue").click()
        button = page.get_by_role("button", name="Confirm import")
        self.shoot(
            "import", page.locator("main a").first, button, page.locator("table")
        )
