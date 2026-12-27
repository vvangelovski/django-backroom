"""Rows below a form, all the ways to show them, and lists that are edited in place."""

import datetime
from decimal import Decimal
from unittest import mock

from django.contrib import admin
from django.core.files.base import ContentFile
from django.test import override_settings
from django.utils import translation
from records import models
from records.admin import ParentAdmin

from tests.round_trips import DIFFERENT, NOT_TRIED, tables
from tests_roundtrips.base import RecordTestCase, make_places, utc


class InlineTestCase(RecordTestCase):
    def setUp(self):
        super().setUp()
        self.places = make_places()

    def make(self, model=models.Parent, text="a\r\nb", **fields):
        """Three rows in each inline, with none of the values that a new row gets."""
        parent = model.objects.create(name="One", **fields)
        base = models.Parent.objects.get(pk=parent.pk)
        usual = {"parent": parent, "note": text}
        for index, place in enumerate(self.places[:3]):
            line = models.Line.objects.create(
                name=f"line {index}",
                amount=Decimal("1234.50"),
                day=datetime.date(2020, 1, 1),
                at=utc(2020, 1, 1, 1, 1, 1),
                place=place,
                **usual,
            )
            line.places.set(self.places)
            models.Ordered.objects.create(parent=parent, name=f"ordered {index}")
            models.Paged.objects.create(name=f"paged {index}", **usual)
            models.Later.objects.create(name=f"later {index}", **usual)
            models.Keyed.objects.create(parent=parent, name=f"keyed {index}")
            models.Special.objects.create(
                name=f"special {index}", extra="more", **usual
            )
            models.Membership.objects.create(parent=parent, place=place)
            models.Link.objects.create(target=base, name=f"link {index}")
        models.Only.objects.create(parent=parent, text=text)
        return parent


class InlineTests(InlineTestCase):
    def test_unchanged(self):
        # Orders without a place keep theirs, although the page shows them in order.
        for grouped in (False, True):
            with override_settings(USE_THOUSAND_SEPARATOR=grouped):
                self.assert_untouched(self.make())
        self.assert_untouched(models.Parent.objects.create(name="No rows"))

    def test_unix_line_breaks(self):
        self.assert_untouched(self.make(text="a\nb"), django=DIFFERENT)

    def test_model_that_extends_another(self):
        self.assert_untouched(self.make(models.Child, note="more"))

    @override_settings(LANGUAGE_CODE="de", USE_THOUSAND_SEPARATOR=True)
    def test_in_german(self):
        with translation.override("de"):
            self.assert_untouched(self.make())

    def test_one_change(self):
        parent = self.make()
        self.assert_saves(parent, {"name": "New"}, {"name": "New"})
        # Lines that are special are in both inlines, so the first ones are plain.
        line = models.Line.objects.filter(parent=parent).order_by("pk").first()
        for name, typed, field, stored in [
            ("name", "New", "name", "New"),
            ("amount", "3", "amount", Decimal(3)),
            ("done", "on", "done", True),
            ("place", "1234", "place_id", 1234),
        ]:
            with self.subTest(name=name):
                self.assert_saves(
                    parent,
                    {f"lines-0-{name}": typed},
                    {f"records.Line {line.pk} {field}": stored},
                )

    def test_deleted_row(self):
        parent = self.make()
        row = models.Paged.objects.filter(parent=parent).order_by("pk").first()
        self.assert_saves(
            parent, {"paged-0-DELETE": "on"}, {f"records.Paged {row.pk}": "deleted"}
        )

    def test_new_row(self):
        parent = self.make()
        for site in (self.backroom, self.django):
            found = self.outcome(site, parent, {"keyed-3-name": "New"})
            self.assertEqual(list(found.values()), ["added"], site)


class NoteA(admin.TabularInline):
    model = models.Paged
    verbose_name_plural = "A"
    extra = 0
    note = "a"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(note=self.note)


class NoteB(NoteA):
    verbose_name_plural = "B"
    note = "b"


class FileA(admin.TabularInline):
    model = models.RowFile
    verbose_name_plural = "A"
    extra = 0
    name = "a"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(name=self.name)


class FileB(FileA):
    verbose_name_plural = "B"
    name = "b"


class CopyTests(InlineTestCase):
    """Save as new leaves the original alone, and the copy has everything."""

    def copy(self, parent, site=None):
        self.save(parent, site=site, button="_saveasnew")
        return models.Parent.objects.latest("pk")

    def names(self, parent, relation):
        return sorted(getattr(parent, relation).values_list("name", flat=True))

    def test_everything(self):
        parent = self.make()
        # Two inlines show these, so there would be two of each.
        models.Special.objects.all().delete()
        before = tables()
        copy = self.copy(parent)
        after = tables()
        for label, rows in before.items():
            for key, row in rows.items():
                self.assertEqual(after[label][key], row, f"{label} {key}")
        for relation in ("lines", "ordered", "paged", "later", "keyed"):
            with self.subTest(relation=relation):
                names = self.names(parent, relation)
                self.assertEqual(self.names(copy, relation), names)
        self.assertEqual(copy.only.text, "a\r\nb")
        for line in copy.lines.all():
            self.assertEqual(line.places.count(), 4)

    def test_two_inlines_of_one_model(self):
        for kind, options in {
            "plain": {},
            "in pages": {"per_page": 2},
            "loaded later": {"lazy": True},
        }.items():
            with self.subTest(kind=kind):
                parent = models.Parent.objects.create(name=kind)
                for index in range(5):
                    for note in "ab":
                        parent.paged.create(name=f"{note}{index}", note=note)
                inlines = [type("A", (NoteA,), options), type("B", (NoteB,), options)]
                with mock.patch.object(ParentAdmin, "inlines", inlines):
                    copy = self.copy(parent)
                    self.assertEqual(
                        self.names(copy, "paged"), self.names(parent, "paged")
                    )
                    self.assert_untouched(parent)

    def test_files_of_two_inlines_of_one_model(self):
        self.use_own_media()
        parent = models.Parent.objects.create(name="One")
        for name in "ab":
            row = models.RowFile(parent=parent, name=name)
            row.file.save(f"{name}.txt", ContentFile(name.encode()))
        with mock.patch.object(ParentAdmin, "inlines", [FileA, FileB]):
            copy = self.copy(parent)
        for row in copy.files.all():
            with row.file.open() as file:
                self.assertEqual(file.read(), row.name.encode())
        self.assertEqual(self.names(copy, "files"), ["a", "b"])


class ListTests(RecordTestCase):
    """``list_editable``: all the rows are sent, also those that nobody touched."""

    def make(self, text):
        for index, place in enumerate(make_places()):
            row = models.Listed.objects.create(
                name=f"row {index}",
                text=text,
                other=text,
                amount=Decimal("1234.50"),
                at=utc(2026, 1, 1, 1, 1, 1),
                level=2,
                done=bool(index % 2),
                place=place,
            )
            row.places.set([place])
        return models.Listed.objects.order_by("pk")[1]

    def test_unchanged(self):
        obj = self.make("a\r\nb")
        for grouped in (False, True):
            with override_settings(USE_THOUSAND_SEPARATOR=grouped):
                self.assert_untouched(obj, button="list")

    def test_unix_line_breaks(self):
        # A change to one row rewrote the text of all of them.
        obj = self.make("a\nb")
        self.assert_untouched(obj, button="list", django=DIFFERENT)
        self.assert_saves(
            obj, {"form-1-amount": "3"}, {"amount": 3}, button="list", django=NOT_TRIED
        )

    def test_mixed_line_breaks(self):
        obj = self.make("a\nb\r\nc")
        options = {"button": "list", "django": DIFFERENT}
        self.assert_untouched(obj, **options)
        self.assert_saves(obj, {"form-1-amount": "3"}, {"amount": 3}, **options)
        # One of its two texts.
        typed = "a\r\nb\r\nd"
        self.assert_saves(obj, {"form-1-text": typed}, {"text": typed}, **options)

    def test_one_change(self):
        obj = self.make("a\r\nb")
        for name, typed, field, stored in [
            ("text", "new", "text", "new"),
            ("amount", "", "amount", None),
            ("at_1", "05:00:00", "at", utc(2026, 1, 1, 4)),
            ("level", "1", "level", 1),
            ("done", None, "done", False),
            ("place", "1234", "place_id", 1234),
        ]:
            with self.subTest(name=name):
                self.assert_saves(
                    obj, {f"form-1-{name}": typed}, {field: stored}, button="list"
                )
