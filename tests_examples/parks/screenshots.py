"""Takes the pictures of the parks guide, with ``tox -e screenshots``."""

from pathlib import Path

from guide.models import Photo, Place

from tests.e2e.camera import CameraTestCase, ExampleCamera
from tests.e2e.film import Film, FilmTestCase
from tests_gis.screenshots import MadeUpStreets

PHOTOS = Path(__file__).parents[2] / "examples/parks/guide/photos"


class ParksScreenshots(MadeUpStreets, ExampleCamera, CameraTestCase):
    seed = "seed_parks"

    def test_map(self):
        page = self.page
        self.enter("editor")
        park = Place.objects.get(name="Skarn Peaks")
        page.set_viewport_size({"width": 1120, "height": 1000})
        page.goto(f"/admin/guide/place/{park.pk}/change/")
        page.get_by_role("tab", name="Map").click()
        page.wait_for_timeout(500)
        self.shoot("parks-map")

    def test_page(self):
        self.enter("editor")
        park = Place.objects.get(name="Skarn Peaks")
        self.page.goto(park.get_absolute_url())
        self.shoot("parks-page")


class ParksAnimations(ExampleCamera, FilmTestCase):
    seed = "seed_parks"

    def test_tree(self):
        """An area goes to another park, and back."""
        page = self.page
        self.enter("editor")
        page.goto("/admin/guide/place/")
        for name in ("Highlands", "Skarn Peaks", "Birch Moor"):
            page.get_by_role("button", name=f"What’s inside {name}").click()
            page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)  # The arrows turn.
        film = Film(self.part(page, page.locator("main h1"), 560))
        film.wait(1200)
        park = page.get_by_role("button", name="Move Birch Moor").bounding_box()
        handle = page.get_by_role("button", name="Move Glacier Lake")
        film.hold(handle, (park["x"] + 30, park["y"] + park["height"] / 2))
        self.expect(page.get_by_text("Moved “Glacier Lake”")).to_be_visible()
        page.wait_for_load_state("networkidle")
        film.wait(1800)
        film.keep_still()
        film.click(page.get_by_role("button", name="Undo"))
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        film.pointers[0] = None
        film.wait(2000)
        film.save("tree-moving")

    def test_gallery(self):
        """Several photos at once, in another order, and one cut to a banner."""
        page = self.page
        self.enter("editor")
        Photo.objects.all().delete()
        page.set_viewport_size({"width": 1200, "height": 760})
        lake = Place.objects.get(name="Glacier Lake")
        page.goto(f"/admin/guide/place/{lake.pk}/change/")
        page.get_by_role("tab", name="Photos").click()
        film = Film((page, {"x": 0, "y": 0, "width": 1200, "height": 760}))
        film.wait(1000)
        button = page.get_by_role("button", name="Add photos")
        film.move(button)
        with page.expect_file_chooser() as chooser:
            button.click()
        names = ("skarn-peaks-in-autumn", "saltwind-islands-from-the-south")
        names += ("skarn-peaks-from-the-south",)
        chooser.value.set_files([PHOTOS / f"{name}.jpg" for name in names])
        tiles = page.locator(".br-tile")
        self.expect(tiles).to_have_count(3)
        page.wait_for_timeout(600)
        film.wait(1400)
        first = tiles.first.bounding_box()
        film.hold(
            tiles.nth(2).locator(".br-handle"), (first["x"] + 30, first["y"] + 60)
        )
        page.wait_for_timeout(300)
        film.wait(1400)
        film.keep_still()
        film.click(tiles.first.get_by_role("button", name="Edit"))
        page.wait_for_timeout(400)
        film.wait(900)
        film.click(page.get_by_role("button", name="Banner"))
        page.wait_for_timeout(300)
        film.wait(2000)
        film.save("gallery-moving")
