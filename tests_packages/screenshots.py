"""Pictures of the packages' pages. See ``tests/e2e/screenshots.py``."""

from decimal import Decimal

from library.models import Book, Topic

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

    def test_tree(self):
        for name, parent in [
            ("Drinks", None),
            ("Food", None),
            ("Household", None),
            ("Coffee", "Drinks"),
            ("Tea", "Drinks"),
            ("Juice", "Drinks"),
            ("Black tea", "Tea"),
            ("Green tea", "Tea"),
            ("Bread", "Food"),
            ("Cheese", "Food"),
        ]:
            if parent is None:
                Topic.add_root(name=name)
            else:
                Topic.objects.get(name=parent).add_child(name=name)
        page = self.page
        page.goto("/admin/library/topic/")
        for name in ["Drinks", "Tea"]:
            page.get_by_role("button", name=f"What’s inside {name}", exact=True).click()
            page.wait_for_load_state("networkidle")
        page.mouse.move(0, 0)
        page.wait_for_timeout(500)  # The arrows turn.
        self.shoot("list-tree", page.locator("main h1"), page.locator("main table"))
