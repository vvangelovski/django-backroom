"""Takes pictures for the documentation. See ``screenshots.py``."""

from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from PIL import Image

from .browser import BrowserTestCase

FOLDER = Path(__file__).resolve().parents[2] / "docs/_static/screenshots"
# Wide enough for the menu and a list, and still readable at the width of the docs.
WINDOW = {"width": 1120, "height": 700}


class CameraTestCase(BrowserTestCase):
    def setUp(self):
        super().setUp()
        FOLDER.mkdir(exist_ok=True)
        self.page.set_viewport_size(WINDOW)
        self.page.set_default_timeout(8000)

    def new_context(self):
        return self.browser.new_context(
            base_url=self.live_server_url,
            device_scale_factor=2,
            reduced_motion="reduce",
        )

    def shoot(self, name, *elements, margin=10):
        """The window, or the part of it that has these elements."""
        page = self.page
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        clip = None
        if elements:
            boxes = [element.bounding_box() for element in elements]
            left = min(box["x"] for box in boxes) - margin
            top = min(box["y"] for box in boxes) - margin
            right = max(box["x"] + box["width"] for box in boxes) + margin
            bottom = max(box["y"] + box["height"] for box in boxes) + margin
            size = page.viewport_size
            left = max(left, page.locator("main").bounding_box()["x"])
            top = max(top, 0)
            clip = {
                "x": left,
                "y": top,
                "width": min(right, size["width"]) - left,
                "height": min(bottom, size["height"]) - top,
            }
        picture = Image.open(BytesIO(page.screenshot(clip=clip)))
        picture.convert("RGB").save(FOLDER / f"{name}.webp", quality=88, method=6)


class ExampleCamera:
    """For an example project with its own sample data and accounts. Goes before a test case."""

    seed = ""
    password = "example"

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # The commands only make accounts with a known password while DEBUG is on.
        changed = override_settings(MEDIA_ROOT=folder.name, DEBUG=True)
        changed.enable()
        self.addCleanup(changed.disable)
        super().setUp()
        self.page.goto("about:blank")
        get_user_model().objects.all().delete()
        call_command(self.seed, stdout=StringIO())

    def enter(self, name, page=None):
        page = page or self.page
        page.context.clear_cookies()
        page.goto("/admin/")
        page.get_by_label("Username").fill(name)
        page.get_by_label("Password").fill(self.password)
        page.get_by_role("button", name="Log in").click()
        self.expect(page).to_have_url(f"{self.live_server_url}/admin/")
