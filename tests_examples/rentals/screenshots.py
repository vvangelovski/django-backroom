"""Takes the pictures of the holiday rentals, with ``tox -e screenshots``."""

from homes.models import Cleaning, Home

from tests.e2e.camera import CameraTestCase, ExampleCamera


class RentalsScreenshots(ExampleCamera, CameraTestCase):
    seed = "seed_rentals"

    def test_list(self):
        self.enter("homes")
        self.page.goto("/admin/homes/home/")
        self.shoot("rentals")

    def test_form(self):
        page = self.page
        self.enter("homes")
        page.set_viewport_size({"width": 1120, "height": 860})
        home = Home.objects.get(name="Pine Cabin")
        page.goto(f"/admin/homes/home/{home.pk}/change/")
        page.get_by_role("tab", name="Letting").click()
        self.shoot("rentals-form")

    def test_phone(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 760})
        self.enter("cleaner")
        cleaning = Cleaning.objects.filter(is_done=False).earliest("day")
        page.goto("/admin/")
        self.shoot("rentals-phone")
        page.goto(f"/admin/homes/cleaning/{cleaning.pk}/change/")
        self.shoot("rentals-phone-form")
