"""Makes the moving pictures of the documentation. See ``animations.py``."""

from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .camera import FOLDER, CameraTestCase

SCALE = 1.5
POINTER = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]


class Film:
    """
    A few pictures a second, only of moments when something happens, with a mouse pointer
    drawn in. ``views`` are pairs of a page and the part of it to show, and a name above
    each if there are several.
    """

    def __init__(self, *views, names=()):
        self.views = views
        self.names = names
        self.pointers = [None] * len(views)
        self.pictures = []
        self.still = None

    # What someone does

    def wait(self, milliseconds):
        self.shoot(milliseconds)

    def move(self, target, view=0):
        box = target.bounding_box()
        end = box["x"] + min(box["width"] / 2, 60), box["y"] + box["height"] / 2
        clip = self.views[view][1]
        start = self.pointers[view] or (
            clip["x"] + clip["width"] * 0.7,
            clip["y"] + clip["height"] * 0.8,
        )
        for step in range(1, 7):
            # Slower at both ends.
            part = step / 6
            part = part * part * (3 - 2 * part)
            self.pointers[view] = tuple(
                a + (b - a) * part for a, b in zip(start, end, strict=True)
            )
            self.shoot(50)
        self.shoot(250)

    def click(self, target, view=0):
        self.move(target, view)
        target.click()

    def type(self, text, view=0):
        for letter in text:
            self.views[view][0].keyboard.type(letter)
            self.shoot(90)

    def drag(self, start, end):
        """By the top left corner, where there's only text."""
        mouse = self.views[0][0].mouse
        a, b = start.bounding_box(), end.bounding_box()
        picture = Image.open(BytesIO(start.screenshot())).convert("RGB")
        self.pointers[0] = a["x"] + 8, a["y"] + 8
        self.shoot(500)
        mouse.move(*self.pointers[0])
        mouse.down()
        for step in range(1, 11):
            place = a["x"] + 8 + (b["x"] - a["x"]) * step / 10, a["y"] + 8 + step * 3
            mouse.move(*place)
            self.pointers[0] = place
            # The browser's own picture of what's dragged isn't in a screenshot.
            self.shoot(70, carried=picture)
        mouse.up()

    def hold(self, handle, place):
        """Drag something by its handle, which follows the mouse by itself."""
        self.move(handle)
        mouse = self.views[0][0].mouse
        start = self.pointers[0]
        mouse.move(*start)
        mouse.down()
        for step in range(1, 13):
            part = step / 12
            part = part * part * (3 - 2 * part)
            self.pointers[0] = tuple(
                a + (b - a) * part for a, b in zip(start, place, strict=True)
            )
            mouse.move(*self.pointers[0])
            self.shoot(70)
        self.shoot(300)
        mouse.up()

    # Pictures

    def shoot(self, milliseconds, carried=None):
        parts = []
        for (page, clip), pointer in zip(self.views, self.pointers, strict=True):
            shot = Image.open(BytesIO(page.screenshot(clip=clip))).convert("RGB")
            if pointer:
                x, y = (
                    (pointer[0] - clip["x"]) * SCALE,
                    (pointer[1] - clip["y"]) * SCALE,
                )
                if carried:
                    faded = Image.new("L", carried.size, 200)
                    shot.paste(carried, (int(x - 8), int(y - 8)), faded)
                points = [(x + a * SCALE, y + b * SCALE) for a, b in POINTER]
                draw = ImageDraw.Draw(shot)
                draw.polygon(points, fill="black", outline="white", width=2)
            parts.append(shot)
        self.add(self.join(parts), milliseconds)

    def join(self, parts):
        if len(parts) == 1:
            return parts[0]
        bar = 42
        width = max(part.width for part in parts)
        height = sum(part.height + bar for part in parts)
        whole = Image.new("RGB", (width, height), "#e8e6e6")
        draw = ImageDraw.Draw(whole)
        top = 0
        for name, part in zip(self.names, parts, strict=True):
            font = ImageFont.load_default(20)
            draw.text((16, top + 9), name, fill="#333333", font=font)
            whole.paste(part, (0, top + bar))
            top += part.height + bar
        return whole

    def add(self, picture, milliseconds):
        if self.pictures:
            last, shown = self.pictures[-1]
            if ImageChops.difference(last, picture).getbbox() is None:
                self.pictures[-1] = last, shown + milliseconds
                return
        self.pictures.append((picture, milliseconds))

    def keep_still(self):
        """This moment is the picture for people who don't want things to move."""
        self.still = self.pictures[-1][0]

    def save(self, name):
        first, *rest = [picture for picture, _shown in self.pictures]
        first.save(
            FOLDER / f"{name}.webp",
            save_all=True,
            append_images=rest,
            duration=[shown for _picture, shown in self.pictures],
            loop=0,
            quality=72,
            method=4,
        )
        still = self.still or self.pictures[-1][0]
        still.save(FOLDER / f"{name}-still.webp", quality=80, method=6)


class FilmTestCase(CameraTestCase):
    def setUp(self):
        super().setUp()
        self.page.set_viewport_size({"width": 1000, "height": 700})

    def new_context(self):
        return self.browser.new_context(
            base_url=self.live_server_url, device_scale_factor=SCALE
        )

    def part(self, page, top, height):
        """From a little above an element, as wide as the content of the page."""
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        main = page.locator("main").bounding_box()
        y = max(0, top.bounding_box()["y"] - 14)
        size = {"width": main["width"], "height": height}
        return page, {"x": main["x"], "y": y, **size}
