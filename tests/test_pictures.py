"""Galleries and picture fields, as far as the server has a part in them."""

import json
import logging
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from shop.admin import OrderLineInline, PhotoInline, ProductAdmin
from shop.models import Photo, Product, Supplier

from backroom import pictures
from backroom.checks import check_model_admins
from backroom.widgets import FileInput

from .test_forms import PIXEL
from .test_views import AdminTestCase


def problems():
    # Another one may say something that depends on the version of Django.
    return [one for one in check_model_admins(None) if one.id == "backroom.E011"]


def image(name="new.png"):
    return SimpleUploadedFile(name, PIXEL, "image/png")


class PictureTestCase(AdminTestCase):
    def setUp(self):
        super().setUp()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        media = override_settings(MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)
        self.supplier = Supplier.objects.create(name="Acme", country="Italy")
        self.photo = Photo.objects.create(
            supplier=self.supplier,
            picture=ContentFile(PIXEL, "barn.png"),
            alt_text="A barn",
            position=1,
        )
        self.url = f"/admin/shop/supplier/{self.supplier.pk}/change/"

    def data(self, *new, **changes):
        data = {
            "name": "Acme",
            "country": "Italy",
            "photos-TOTAL_FORMS": 1 + len(new),
            "photos-INITIAL_FORMS": 1,
            "photos-0-id": self.photo.pk,
            "photos-0-supplier": self.supplier.pk,
            "photos-0-alt_text": "A barn",
            "photos-0-position": 1,
            **changes,
        }
        for index, values in enumerate(new, 1):
            data.update({f"photos-{index}-{name}": v for name, v in values.items()})
        return data

    def options(self, **options):
        patch = mock.patch.dict(PhotoInline.picture_fields, {"picture": options})
        patch.start()
        self.addCleanup(patch.stop)

    def set(self, admin=PhotoInline, **attributes):
        for name, value in attributes.items():
            patch = mock.patch.object(admin, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)


class GalleryTests(PictureTestCase):
    def test_page(self):
        page = self.client.get(self.url)
        self.assertOwnPage(page)
        inline = page.context["below"][-1]
        self.assertTrue(inline.is_gallery)
        # No empty rows, though the inline has the usual three.
        self.assertEqual(len(inline.items), 1)
        item = inline.items[0]
        self.assertEqual([row.name for row in item.shown_rows], ["alt_text"])
        self.assertEqual([row.name for row in item.more_rows], ["caption", "credit"])
        self.assertContains(page, 'data-br-file-alt-value="photos-0-alt_text"')
        self.assertContains(page, 'data-br-file-focus-value="photos-0-focus"')
        self.assertContains(
            page, '<input type="hidden" name="photos-0-focus" id="id_photos-0-focus">'
        )
        self.assertContains(page, ">barn.png</a>")
        self.assertContains(page, 'id="br-pictures"', count=1)

    def test_a_required_field_is_not_in_the_fold(self):
        field = Photo._meta.get_field("credit")
        with mock.patch.object(field, "blank", False):
            item = self.client.get(self.url).context["below"][-1].items[0]
        self.assertEqual([row.name for row in item.shown_rows], ["alt_text", "credit"])

    def test_what_cannot_be_opened(self):
        self.assertContains(self.client.get(self.url), ".heic")
        # As with pillow-heif.
        kinds = ["png", *pictures.OFTEN_REFUSED]
        with mock.patch.object(
            pictures, "get_available_image_extensions", return_value=kinds
        ):
            self.assertNotContains(self.client.get(self.url), ".heic")

    def test_saving(self):
        new = {"picture": image(), "alt_text": "New", "focus": "42% 31.5%"}
        response = self.client.post(self.url, self.data({**new, "position": 2}))
        self.assertRedirects(response, "/admin/shop/supplier/")
        photo = self.supplier.photos.last()
        self.assertEqual((photo.alt_text, photo.focus), ("New", "42% 31.5%"))

    def test_the_point_goes_into_styles(self):
        for point in ("0% 100%", "7.5% 0%", ""):
            response = self.client.post(
                self.url, self.data(**{"photos-0-focus": point})
            )
            self.assertEqual(response.status_code, 302, point)
        for point in ("101% 0%", "1% 1%; color: red", "center", "1 1", "1.55% 1%"):
            response = self.client.post(
                self.url, self.data(**{"photos-0-focus": point})
            )
            self.assertContains(response, "isn’t a point on", status_code=422)

    def test_what_was_stored_before_may_stay(self):
        Photo.objects.update(focus="center")
        response = self.client.post(self.url, self.data(**{"photos-0-focus": "center"}))
        self.assertEqual(response.status_code, 302)

    def test_someone_who_may_only_look(self):
        user = get_user_model().objects.create_user("vi", password="x", is_staff=True)
        names = ["view_supplier", "view_photo"]
        user.user_permissions.set(Permission.objects.filter(codename__in=names))
        self.client.force_login(user)
        page = self.client.get(self.url)
        self.assertContains(page, "barn")
        self.assertNotContains(page, 'type="file"')
        self.assertNotContains(page, "Add photos")
        self.assertNotContains(page, "data-br-file-edit-value")

    def test_a_missing_picture_does_not_break_the_page(self):
        Photo.objects.update(picture="")
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.set(readonly_fields=["picture"])
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_not_for_an_inline_without_a_picture(self):
        self.assertFalse(pictures.is_gallery(OrderLineInline))
        with mock.patch.object(OrderLineInline, "gallery", True, create=True):
            self.assertFalse(pictures.is_gallery(OrderLineInline))
            self.assertEqual(len(problems()), 1)

    def test_fields_beside_each_other(self):
        self.set(fields=[("picture", "alt_text"), "focus", "position"])
        self.assertTrue(pictures.is_gallery(PhotoInline))
        self.assertEqual(problems(), [])

    def test_a_gallery_with_another_file(self):
        form = forms.modelform_factory(Photo, fields=["picture", "alt_text"])
        form.base_fields["contract"] = forms.FileField(required=False)
        for name in ("picture", "contract"):
            widget = FileInput()
            form.base_fields[name].widget = widget
        self.assertEqual(pictures.takes_many(form()), "")
        self.assertEqual(pictures.takes_many(form(), "picture"), "picture")

    def test_a_picture_that_nobody_may_choose(self):
        self.set(readonly_fields=["picture"])
        self.assertNotContains(self.client.get(self.url), "br-tile-add")

    def test_several_files_need_one_field_to_go_to(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'data-br-inline-files-value="picture"')
        self.assertNotContains(
            self.client.get("/admin/shop/order/add/"), "inline-files"
        )


class KeptFileTests(PictureTestCase):
    headers = {"HTTP_X_BACKROOM_KEEPS_FILES": "1"}

    def test_the_browser_puts_the_file_back(self):
        data = self.data({"picture": image(), "position": 2}, name="")
        page = self.client.post(self.url, data, **self.headers)
        found = re.search(
            r'<p class="br-problem" data-kept="([^"]+)" data-file="new.png" data-size="(\d+)" hidden>',
            page.content.decode(),
        )
        self.assertEqual(found.groups(), ("photos-1-picture", str(len(PIXEL))))

    def test_without_our_script(self):
        data = self.data({"picture": image(), "position": 2}, name="")
        page = self.client.post(self.url, data)
        self.assertNotContains(page, "data-kept", status_code=422)
        self.assertContains(page, "Choose “new.png” again", status_code=422)

    def test_a_file_that_is_refused(self):
        broken = SimpleUploadedFile("new.png", b"x", "image/png")
        data = self.data({"picture": broken, "position": 2})
        page = self.client.post(self.url, data, **self.headers)
        self.assertNotContains(page, "data-kept", status_code=422)


class OptionTests(PictureTestCase):
    def test_ratios(self):
        self.options(ratios=["free", ("Wide", "16:9")], max_size=900)
        page = self.client.get(self.url)
        widget = page.context["below"][-1].items[0].form.fields["picture"].widget
        self.assertEqual(json.loads(widget.ratios), [["", "free"], ["Wide", "16:9"]])
        self.assertContains(page, 'data-br-file-max-value="900"')

    def test_no_editor(self):
        self.options(edit=False)
        page = self.client.get(self.url)
        self.assertNotContains(page, "data-br-file-edit-value")

    def test_a_small_version(self):
        self.set(thumbnail="small")
        cases = [
            (Photo, property(lambda photo: "/small.jpg")),
            (Photo, lambda photo: "/small.jpg"),
            (PhotoInline, lambda inline, photo: "/small.jpg"),
        ]
        for place, small in cases:
            self.set(place, small=small)
            page = self.client.get(self.url)
            self.assertContains(page, '<img src="/small.jpg"', count=1)
            self.assertEqual(problems(), [])

    def test_a_small_version_that_is_not_there(self):
        self.set(thumbnail="small")

        def fail(photo):
            raise ValueError("No picture")

        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        for small in (fail, lambda photo: None, lambda photo: "<img src=x>"):
            self.set(Photo, small=small)
            page = self.client.get(self.url)
            self.assertContains(page, f'<img src="{self.photo.picture.url}"')

    def test_a_small_version_of_a_file_that_is_not_stored_yet(self):
        asked = mock.Mock(return_value="/small.jpg")
        self.set(thumbnail="small", small=lambda inline, photo: asked())
        data = self.data(name="", **{"photos-0-picture": image()})
        page = self.client.post(self.url, data)
        self.assertEqual(page.status_code, 422)
        asked.assert_not_called()

    def test_a_column_named_thumbnail(self):
        column = lambda admin, obj: "<img>"  # noqa: E731
        with mock.patch.object(ProductAdmin, "thumbnail", column, create=True):
            page = self.client.get(f"/admin/shop/product/{self.product.pk}/change/")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(problems(), [])

    def test_mistakes(self):
        cases = [
            ({"picture": []}, "must be a dictionary"),
            ({"photo": {}}, "no ImageField by that name"),
            ({"picture": {"ratio": []}}, "has 'ratio'"),
            ({"picture": {"max_size": "2400"}}, "max_size can't be '2400'"),
            ({"picture": {"alt": "position"}}, "no text field named 'position'"),
            ({"picture": {"focus": "point"}}, "no text field named 'point'"),
            ({"picture": {"ratios": ["16/9"]}}, "'16/9' isn't a shape"),
            ({"picture": {"ratios": ["0:9"]}}, "'0:9' isn't a shape"),
            ({"picture": {"ratios": [("Wide",)]}}, "isn't a shape"),
            (["picture"], "picture_fields must be a dictionary"),
        ]
        for options, message in cases:
            with mock.patch.object(PhotoInline, "picture_fields", options):
                (problem,) = problems()
                self.assertIn(message, problem.msg)
        self.set(fields=["picture", "alt_text", "position"])
        (problem,) = problems()
        self.assertIn("'focus' isn't in fields", problem.msg)

    def test_a_small_version_that_nothing_has(self):
        self.set(thumbnail="tiny")
        (problem,) = problems()
        self.assertIn("thumbnail names 'tiny'", problem.msg)


class SingleFieldTests(PictureTestCase):
    def test_without_any_options(self):
        Product.objects.update(image=ContentFile(PIXEL, "tea.png"))
        self.product.image.save("tea.png", ContentFile(PIXEL))
        page = self.client.get(f"/admin/shop/product/{self.product.pk}/change/")
        self.assertContains(page, "data-br-file-edit-value")
        self.assertContains(page, 'id="br-pictures"')
        name = Path(self.product.image.name).name
        self.assertContains(page, f'title="products/{name}"')

    def test_a_page_without_files(self):
        page = self.client.get("/admin/shop/category/add/")
        self.assertNotContains(page, 'id="br-pictures"')
