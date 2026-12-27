"""Choosing, dropping, ordering and editing pictures, in a real browser."""

import base64
import io
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.test import override_settings
from PIL import Image
from shop.admin import PhotoInline
from shop.models import Category, Photo, Product, Supplier

from .browser import BrowserTestCase

# The four corners, to see how a picture was turned.
CORNERS = [(220, 40, 40), (40, 180, 60), (50, 70, 210), (240, 220, 60)]
RED, GREEN, BLUE, YELLOW = CORNERS

# Puts files where a drag from the desktop would.
DROP = """([target, files, event]) => {
  const data = new DataTransfer();
  for (const [name, type, content] of files) {
    const bytes = Uint8Array.from(atob(content), (letter) => letter.charCodeAt(0));
    data.items.add(new File([bytes], name, { type, lastModified: 1 }));
  }
  const place = document.querySelector(target);
  const options = { bubbles: true, cancelable: true };
  if (event === "paste") {
    const pasting = new Event("paste", options);
    // Firefox leaves it empty when a script gives it to a ClipboardEvent.
    Object.defineProperty(pasting, "clipboardData", { value: data });
    place.dispatchEvent(pasting);
    return;
  }
  for (const kind of ["dragover", "drop"]) {
    place.dispatchEvent(new DragEvent(kind, { ...options, dataTransfer: data }));
  }
}"""


def picture(width=600, height=400, kind="JPEG"):
    """Red and green above blue and yellow."""
    image = Image.new("RGB", (width, height))
    half = (width // 2, height // 2)
    for index, colour in enumerate(CORNERS):
        place = (index % 2 * half[0], index // 2 * half[1])
        image.paste(colour, (*place, place[0] + half[0], place[1] + half[1]))
    data = io.BytesIO()
    image.save(data, kind, quality=95)
    return data.getvalue()


def is_like(colour, other):
    return all(abs(a - b) < 25 for a, b in zip(colour, other))


class PictureTestCase(BrowserTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        media = override_settings(MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)
        self.supplier = Supplier.objects.create(name="Acme", country="Italy")
        self.url = f"/admin/shop/supplier/{self.supplier.pk}/change/"
        super().setUp()

    def tearDown(self):
        # A picture may still be on its way, while the database is emptied.
        self.page.close()
        super().tearDown()

    def store(self, *names, **values):
        for position, name in enumerate(names, 1):
            Photo.objects.create(
                supplier=self.supplier,
                picture=ContentFile(picture(), name),
                position=position,
                **values,
            )

    def files(self, *names, size=(600, 400)):
        return [
            # Each its own, or it would count as the same file twice.
            {
                "name": name,
                "mimeType": "image/jpeg",
                "buffer": picture(size[0] + number, size[1]),
            }
            for number, name in enumerate(names)
        ]

    def drop(self, target, *files, event="drop"):
        self.page.evaluate(DROP, [target, files, event])

    def dropped(self, name, kind="image/jpeg", content=None):
        data = picture() if content is None else content
        return [name, kind, base64.b64encode(data).decode()]

    @property
    def tiles(self):
        return self.page.locator(".br-tile")

    @property
    def viewer(self):
        return self.page.get_by_role("dialog", name="Picture")

    def button(self, name, within=None):
        return (within or self.page).get_by_role("button", name=name, exact=True)

    def choose(self, *names, **options):
        with self.page.expect_file_chooser() as chooser:
            self.page.get_by_role("button", name="Add photos").click()
        chooser.value.set_files(self.files(*names, **options))

    def save(self):
        # That of the last time.
        self.page.evaluate(
            "document.querySelectorAll('.br-message').forEach((one) => one.remove())"
        )
        self.button("Save and continue editing").click()
        self.expect(self.page.get_by_text("was changed successfully")).to_be_visible()

    def names(self):
        """The stored ones in their order, without what the storage added."""
        found = self.supplier.photos.values_list("picture", flat=True)
        return [re.sub(r"_\w{7}(?=\.)", "", Path(name).name) for name in found]

    def shown(self):
        return [
            text.split(",")[0].strip()
            for text in self.tiles.locator(".br-file-name").all_inner_texts()
        ]


class GalleryTests(PictureTestCase):
    def test_many_at_once(self):
        self.page.goto(self.url)
        self.choose("c.jpg", "a.jpg", "b.jpg")
        self.expect(self.tiles).to_have_count(3)
        self.expect(self.page.get_by_text("3 without alternative text")).to_be_visible()
        self.button("Sort by file name").click()
        self.tiles.nth(1).get_by_label("Alternative text").fill("A field")
        self.expect(self.page.get_by_text("2 without alternative text")).to_be_visible()
        self.save()
        self.assertEqual(self.names(), ["a.jpg", "b.jpg", "c.jpg"])
        self.assertEqual(self.supplier.photos.all()[1].alt_text, "A field")

    def test_files_survive_a_mistake(self):
        self.page.goto(self.url)
        self.choose("a.jpg", "b.jpg")
        self.page.get_by_label("Name").fill("")
        self.button("Save and continue editing").click()
        self.expect(self.page.get_by_text("This field is required.")).to_be_visible()
        self.expect(self.page.get_by_text("Choose “a.jpg” again")).to_have_count(0)
        self.assertEqual(self.shown(), ["a.jpg", "b.jpg"])
        self.page.get_by_label("Name").fill("Acme")
        self.save()
        self.assertEqual(self.names(), ["a.jpg", "b.jpg"])

    def test_what_is_left_out(self):
        with override_settings(DATA_UPLOAD_MAX_NUMBER_FILES=2):
            self.page.goto(self.url)
        a, b = self.dropped("a.jpg"), self.dropped("b.jpg")
        # Pillow can't read what an iPhone makes, so don't wait for the server to say so.
        self.drop(".br-gallery", self.dropped("IMG_1.HEIC", "image/heic"))
        self.expect(
            self.page.get_by_text("“IMG_1.HEIC” can’t go here.")
        ).to_be_visible()
        self.expect(self.tiles).to_have_count(0)
        self.drop(".br-gallery", a, a, self.dropped("notes.txt", "text/plain"))
        self.expect(self.tiles).to_have_count(1)
        told = self.page.locator(".br-inline > .br-problem")
        self.expect(told).to_contain_text("“notes.txt” can’t go here.")
        self.expect(told).to_contain_text("because they’re already here: 1.")
        self.drop(".br-gallery", b, self.dropped("c.jpg"))
        self.expect(self.tiles).to_have_count(2)
        self.expect(told).to_contain_text("because one form can’t send more files: 1.")
        with override_settings(DATA_UPLOAD_MAX_NUMBER_FILES=2):
            self.save()
        self.assertEqual(self.names(), ["a.jpg", "b.jpg"])

    def test_no_more_fields_than_django_takes(self):
        self.store("a.jpg")
        with override_settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=40):
            self.page.goto(self.url)
            self.choose(*(f"{number}.jpg" for number in range(9)))
            self.expect(
                self.page.get_by_text("one form can’t send more")
            ).to_be_visible()
            self.assertGreater(self.tiles.count(), 2)
            self.save()

    def test_texts_with_several_lines(self):
        self.store("a.jpg", alt_text="one\ntwo")
        field = Photo._meta.get_field("alt_text")
        with mock.patch.object(field, "formfield", self.text_area(field)):
            self.page.goto(self.url)
            self.tiles.first.locator(".br-file-picture a").click()
            box = self.viewer.get_by_label("Alternative text")
            self.expect(box).to_have_value("one\ntwo")
            box.press("Control+End")
            box.press("Enter")
            box.press_sequentially("three")
            self.page.keyboard.press("Escape")
            self.save()
        text = self.supplier.photos.get().alt_text.replace("\r", "")
        self.assertEqual(text, "one\ntwo\nthree")

    @staticmethod
    def text_area(field):
        make = field.formfield
        return lambda **kwargs: make(**{**kwargs, "widget": forms.Textarea})

    def test_order_by_mouse_and_keys(self):
        self.store("a.jpg", "b.jpg", "c.jpg")
        self.page.goto(self.url)
        self.tiles.first.scroll_into_view_if_needed()
        handle = self.tiles.nth(2).locator(".br-handle").bounding_box()
        target = self.tiles.nth(0).bounding_box()
        self.page.mouse.move(handle["x"] + 9, handle["y"] + 9)
        self.page.mouse.down()
        self.page.mouse.move(target["x"] + 40, target["y"] + 60, steps=8)
        self.page.mouse.up()
        self.assertEqual(self.shown(), ["c.jpg", "a.jpg", "b.jpg"])
        self.tiles.nth(1).locator(".br-handle").press("ArrowRight")
        self.assertEqual(self.shown(), ["c.jpg", "b.jpg", "a.jpg"])
        self.save()
        self.assertEqual(self.names(), ["c.jpg", "b.jpg", "a.jpg"])

    def test_several_at_once(self):
        self.store("a.jpg", "b.jpg", "c.jpg", "d.jpg")
        self.page.goto(self.url)
        ticks = self.page.get_by_role("checkbox", name="Select", exact=True)
        ticks.nth(1).check()
        ticks.nth(3).click(modifiers=["Shift"])
        self.expect(self.page.get_by_text("3 selected")).to_be_visible()
        self.button("Fill in").click()
        self.page.get_by_role("combobox", name="Fill in").select_option("Credit")
        self.page.get_by_role("textbox", name="Credit").last.press_sequentially("Ana")
        self.page.keyboard.press("Enter")
        self.button("Crop alike").click()
        self.page.get_by_role("combobox", name="Crop alike").select_option("Banner")
        self.page.keyboard.press("Enter")
        self.button("Move to the start").click()
        ticks.nth(0).uncheck()
        ticks.nth(1).uncheck()
        self.button("Delete", self.page.locator(".br-gallery-tools")).click()
        self.save()
        self.assertEqual(self.names(), ["b.jpg", "c.jpg", "a.jpg"])
        first, second, last = self.supplier.photos.all()
        self.assertEqual([first.credit, second.credit, last.credit], ["Ana", "Ana", ""])
        self.assertEqual((first.picture.width, first.picture.height), (600, 200))
        self.assertEqual((last.picture.width, last.picture.height), (600, 400))

    def test_texts_in_the_viewer(self):
        self.store("a.jpg", "b.jpg", "c.jpg")
        Photo.objects.filter(position=1).update(alt_text="Known")
        self.page.goto(self.url)
        self.button("2 without alternative text").click()
        self.expect(self.viewer).to_contain_text("1 / 2")
        self.expect(self.viewer).to_contain_text("600 × 400")
        self.page.keyboard.type("Second")
        self.page.keyboard.press("Enter")
        self.expect(self.viewer).to_contain_text("2 / 2")
        self.page.keyboard.type("Third")
        # The last one, so it's done.
        self.page.keyboard.press("Enter")
        self.expect(self.viewer).to_be_hidden()
        # The button is gone, so the keyboard goes on from the picture.
        last = self.tiles.last.get_by_label("Alternative text")
        self.expect(last).to_be_focused()
        self.save()
        texts = list(self.supplier.photos.values_list("alt_text", flat=True))
        self.assertEqual(texts, ["Known", "Second", "Third"])

    def test_the_arrow_keys_in_the_viewer(self):
        self.store("a.jpg", "b.jpg")
        self.page.goto(self.url)
        self.tiles.first.locator(".br-file-picture a").click()
        self.expect(self.viewer).to_contain_text("a.jpg")
        self.button("Next", self.viewer).focus()
        self.page.keyboard.press("ArrowRight")
        self.expect(self.viewer).to_contain_text("b.jpg")
        self.page.keyboard.press("ArrowRight")
        self.expect(self.viewer).to_contain_text("a.jpg")

    def test_removing_a_new_one(self):
        self.page.goto(self.url)
        self.choose("a.jpg", "b.jpg")
        self.button("Remove", self.tiles.first).click()
        self.expect(self.tiles).to_have_count(1)
        self.save()
        self.assertEqual(self.names(), ["b.jpg"])

    def test_someone_who_may_only_look(self):
        self.store("a.jpg")
        user = get_user_model().objects.get()
        user.is_superuser = False
        user.save()
        names = ["view_supplier", "view_photo"]
        user.user_permissions.set(Permission.objects.filter(codename__in=names))
        self.page.goto(self.url)
        self.tiles.first.locator(".br-file-picture a").click()
        self.expect(self.viewer).to_contain_text("a.jpg")
        self.expect(self.button("Edit", self.viewer)).to_be_hidden()
        self.expect(self.page.get_by_role("button", name="Add photos")).to_have_count(0)

    def test_on_a_phone(self):
        self.store("a.jpg", "b.jpg", "c.jpg")
        self.page.set_viewport_size({"width": 390, "height": 800})
        self.page.goto(self.url)
        wide = "document.documentElement.scrollWidth > innerWidth"
        self.assertFalse(self.page.evaluate(wide))
        self.button("Edit", self.tiles.first).click()
        self.button("Banner", self.viewer).click()
        self.button("Use this", self.viewer).click()
        self.save()
        self.assertEqual(self.supplier.photos.first().picture.height, 200)


class EditorTests(PictureTestCase):
    def setUp(self):
        super().setUp()
        self.store("a.jpg")
        self.page.goto(self.url)

    def open(self):
        self.button("Edit", self.tiles.first).click()
        self.expect(self.button("Use this", self.viewer)).to_be_visible()

    def use(self):
        self.button("Use this", self.viewer).click()
        self.expect(self.viewer).to_be_hidden()

    def stored(self):
        self.save()
        with Image.open(self.supplier.photos.first().picture.path) as image:
            return image.convert("RGB")

    def corners(self, image):
        width, height = image.size
        places = [(9, 9), (width - 9, 9), (9, height - 9), (width - 9, height - 9)]
        found = [image.getpixel(place) for place in places]
        return [
            next((known for known in CORNERS if is_like(colour, known)), colour)
            for colour in found
        ]

    def test_turning_and_mirroring(self):
        self.open()
        self.button("Right", self.viewer).click()
        self.button("Mirror", self.viewer).click()
        self.button("Mirror", self.viewer).click()
        self.button("Undo", self.viewer).click()
        self.use()
        image = self.stored()
        self.assertEqual(image.size, (400, 600))
        # Turned, blue is at the top left. Mirrored, at the top right.
        self.assertEqual(self.corners(image), [RED, BLUE, GREEN, YELLOW])

    def test_cropping_by_mouse(self):
        self.open()
        frame = self.viewer.locator(".br-viewer-frame").bounding_box()
        handle = self.viewer.locator("[data-edge=se]").bounding_box()
        self.page.mouse.move(handle["x"] + 22, handle["y"] + 22)
        self.page.mouse.down()
        self.page.mouse.move(
            frame["x"] + frame["width"] / 2 - 9,
            frame["y"] + frame["height"] / 2 - 9,
            steps=5,
        )
        self.page.mouse.up()
        self.use()
        image = self.stored()
        self.assertAlmostEqual(image.width, 294, delta=6)
        self.assertEqual(set(self.corners(image)), {RED})

    def test_cropping_by_keys(self):
        self.open()
        self.button("Card", self.viewer).click()
        self.viewer.locator(".br-crop").focus()
        for _ in range(20):
            self.page.keyboard.press("Shift+ArrowLeft")
        for _ in range(60):
            self.page.keyboard.press("ArrowRight")
        for _ in range(60):
            self.page.keyboard.press("ArrowDown")
        self.page.keyboard.press("Enter")
        self.expect(self.viewer).to_be_hidden()
        image = self.stored()
        self.assertAlmostEqual(image.width / image.height, 4 / 3, delta=0.01)
        self.assertLess(image.width, 500)
        self.assertEqual(self.corners(image)[3], YELLOW)

    def test_starts_from_the_original_again(self):
        self.open()
        self.button("Banner", self.viewer).click()
        self.use()
        self.open()
        self.expect(self.viewer).to_contain_text("600 × 200")
        self.button("Free", self.viewer).click()
        self.button("As it is", self.viewer).click()
        self.expect(self.viewer.locator(".br-viewer-size")).to_have_text("600 × 400")
        self.use()
        self.assertEqual(self.stored().size, (600, 400))

    def test_leaving_it_changes_nothing(self):
        before = self.supplier.photos.first().picture.name
        self.open()
        self.button("Right", self.viewer).click()
        asked = []

        def answer(dialog):
            asked.append(dialog.message)
            dialog.accept() if len(asked) > 1 else dialog.dismiss()

        self.page.on("dialog", answer)
        self.page.keyboard.press("Escape")
        self.expect(self.button("Use this", self.viewer)).to_be_visible()
        # Browsers close it at the second one, unless something was done in between.
        self.viewer.locator(".br-crop").press("ArrowRight")
        self.page.keyboard.press("Escape")
        self.expect(self.viewer).to_be_hidden()
        self.assertEqual(asked, ["Discard what you did to this picture?"] * 2)
        self.stored()
        self.assertEqual(self.supplier.photos.first().picture.name, before)

    def test_undoing_by_keyboard(self):
        self.open()
        self.button("Right", self.viewer).click()
        undo, redo = self.button("Undo", self.viewer), self.button("Redo", self.viewer)
        # It's drawn a moment later, and a button that's off can't take the key.
        self.expect(undo).to_be_enabled()
        undo.press("Enter")
        self.expect(redo).to_be_focused()
        redo.press("Enter")
        self.expect(undo).to_be_focused()

    def test_light(self):
        self.open()
        slider = self.viewer.get_by_role("slider", name="Colour strength")
        slider.focus()
        self.page.keyboard.press("Home")
        self.use()
        red, green, blue = self.stored().getpixel((9, 9))
        self.assertLess(max(red, green, blue) - min(red, green, blue), 8)

    def test_the_point_that_matters(self):
        before = self.supplier.photos.first().picture.name
        self.open()
        frame = self.viewer.locator(".br-viewer-frame").bounding_box()
        dot = self.viewer.locator(".br-focus").bounding_box()
        self.page.mouse.move(dot["x"] + 16, dot["y"] + 16)
        self.page.mouse.down()
        self.page.mouse.move(
            frame["x"] + frame["width"] * 0.8, frame["y"] + frame["height"] * 0.25
        )
        self.page.mouse.up()
        self.use()
        self.stored()
        photo = self.supplier.photos.first()
        left, top = (float(part.rstrip("%")) for part in photo.focus.split())
        self.assertAlmostEqual(left, 80, delta=1)
        self.assertAlmostEqual(top, 25, delta=1)
        # The picture itself is the same, so it isn't sent again.
        self.assertEqual(photo.picture.name, before)
        # A crop is made around it, and the point moves along.
        self.open()
        self.button("Banner", self.viewer).click()
        self.use()
        self.stored()
        photo = self.supplier.photos.first()
        self.assertEqual(photo.picture.height, 200)
        left, top = (float(part.rstrip("%")) for part in photo.focus.split())
        self.assertAlmostEqual(top, 50, delta=2)

    def test_large_photos_are_made_smaller(self):
        self.choose("large.jpg", size=(3000, 1500))
        # Straight away, so saving has to wait for it.
        self.save()
        photo = self.supplier.photos.last()
        self.assertEqual((photo.picture.width, photo.picture.height), (2400, 1200))

    def test_a_picture_that_moves(self):
        data = io.BytesIO()
        Image.new("RGB", (40, 40), RED).save(data, "GIF")
        self.drop(".br-gallery", self.dropped("a.gif", "image/gif", data.getvalue()))
        self.button("Edit", self.tiles.nth(1)).click()
        self.expect(self.viewer).to_contain_text("This picture moves")
        self.button("Close", self.viewer).click()
        self.expect(self.viewer).to_be_hidden()

    def test_a_picture_that_is_gone(self):
        Path(self.supplier.photos.first().picture.path).unlink()
        self.page.goto(self.url)
        # The browser says so in its console, and the page in its own words.
        self.button("Edit", self.tiles.first).click()
        self.expect(self.viewer).to_contain_text("This picture can’t be opened here.")

    def test_going_back_to_the_old_one(self):
        Photo.objects.update(focus="80% 25%")
        before = self.supplier.photos.first().picture.name
        self.page.goto(self.url)
        self.open()
        self.button("Banner", self.viewer).click()
        self.use()
        point = self.page.locator("[name=photos-0-focus]")
        self.expect(point).to_have_value("80% 50%")
        self.button("Keep the old one", self.tiles.first).click()
        self.expect(point).to_have_value("80% 25%")
        # In the editor too, without sending the same picture again.
        self.open()
        self.button("Right", self.viewer).click()
        self.use()
        self.open()
        self.button("Start over", self.viewer).click()
        self.use()
        self.stored()
        photo = self.supplier.photos.first()
        self.assertEqual((photo.picture.name, photo.focus), (before, "80% 25%"))

    def test_another_picture_has_another_point(self):
        Photo.objects.update(focus="80% 25%")
        self.page.goto(self.url)
        self.tiles.first.locator("input[type=file]").set_input_files(
            self.files("b.jpg")
        )
        self.expect(self.page.locator("[name=photos-0-focus]")).to_have_value("")

    def test_the_same_photo_after_it_was_made_smaller(self):
        large = self.dropped("large.jpg", content=picture(3000, 1500))
        for _ in range(2):
            self.drop(".br-gallery", large)
            self.expect(self.tiles).to_have_count(2)
            self.page.wait_for_timeout(500)
        self.expect(
            self.page.get_by_text("because they’re already here")
        ).to_be_visible()

    def test_another_one_chosen_during_a_crop(self):
        # Decoding takes as long as the test wants it to.
        self.page.evaluate(
            """() => {
              const decode = window.createImageBitmap;
              window.createImageBitmap = async (file) => {
                await new Promise((done) => { window.goOn = done; });
                return decode(file);
              };
            }"""
        )
        self.page.get_by_role("checkbox", name="Select", exact=True).check()
        self.button("Crop alike").click()
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("() => Boolean(window.goOn)")
        self.tiles.first.locator("input[type=file]").set_input_files(
            self.files("b.jpg")
        )
        self.page.evaluate("window.goOn()")
        self.page.wait_for_timeout(300)
        self.assertEqual(self.shown(), ["b.jpg"])


class FieldTests(PictureTestCase):
    def setUp(self):
        super().setUp()
        category = Category.objects.create(name="Drinks", slug="drinks")
        self.product = Product.objects.create(
            name="Tea", category=category, unit_price=1
        )
        self.product_url = f"/admin/shop/product/{self.product.pk}/change/"

    def test_one_picture(self):
        self.page.goto(self.product_url)
        field = self.page.locator("[data-field=image]")
        self.drop("[data-field=image] .br-file", self.dropped("tea.jpg"))
        self.expect(field.get_by_text("tea.jpg")).to_be_visible()
        self.button("Remove", field).click()
        self.expect(field.get_by_text("tea.jpg")).to_be_hidden()
        self.expect(self.button("Choose a picture", field)).to_have_count(0)
        self.drop(
            "[data-field=image] .br-file", self.dropped("notes.txt", "text/plain")
        )
        self.expect(field.get_by_text("“notes.txt” can’t go here.")).to_be_visible()
        self.drop(
            "[data-field=image] .br-file", self.dropped("green.jpg"), event="paste"
        )
        self.expect(field.get_by_text("green.jpg")).to_be_visible()
        self.save()
        self.product.refresh_from_db()
        self.assertEqual(self.product.image.name, "products/green.jpg")
        field.get_by_label("Remove").check()
        self.save()
        self.product.refresh_from_db()
        self.assertFalse(self.product.image)

    def test_a_row_that_is_empty_again(self):
        with mock.patch.object(PhotoInline, "gallery", False):
            self.page.goto(self.url)
            self.drop(".br-inline", self.dropped("b.jpg"))
            row = self.page.locator(".br-inline tbody").first
            self.expect(row).to_contain_text("b.jpg")
            row.locator("[data-br-file-target=undo]").click()
            self.save()
        self.assertEqual(self.names(), [])

    def test_beside_the_box(self):
        self.page.goto(self.product_url)
        self.page.evaluate("window.isSame = true")
        self.drop("h1", self.dropped("tea.jpg"))
        self.assertTrue(self.page.evaluate("window.isSame"))

    def test_rows_of_a_table(self):
        self.store("a.jpg")
        with mock.patch.object(PhotoInline, "gallery", False):
            self.page.goto(self.url)
            rows = self.page.locator(".br-inline tbody:not([hidden])")
            before = rows.count()
            self.drop(".br-inline", self.dropped("b.jpg"), self.dropped("c.jpg"))
            # The empty ones that Django shows are filled first.
            self.expect(rows).to_have_count(before)
            self.expect(rows.nth(1)).to_contain_text("b.jpg")
            self.expect(rows.nth(2)).to_contain_text("c.jpg")
            # One file on a row that has a picture replaces it.
            self.drop(".br-inline tbody .br-file", self.dropped("new.jpg"))
            self.expect(rows.nth(0)).to_contain_text("new.jpg")
            self.save()
        self.assertEqual(self.names(), ["new.jpg", "b.jpg", "c.jpg"])
