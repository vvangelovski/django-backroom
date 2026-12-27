"""Relations, files, and what the form hides or never shows."""

import datetime
from decimal import Decimal
from io import BytesIO
from unittest import skipUnless

from django.core.files.base import ContentFile
from django.test import override_settings
from records import models

from tests.round_trips import NOT_TRIED, SAME
from tests_roundtrips.base import RecordTestCase, make_coded, make_places, utc

try:
    from PIL import Image
except ImportError:
    Image = None

TO_ONE = [
    "plain",
    "by_code",
    "searched",
    "searched_by_code",
    "raw",
    "raw_by_code",
    "radio",
    "only_open",
    "one",
]
TO_MANY = ["many", "many_two_lists", "many_searched", "many_raw", "many_ticked"]


class RelationTests(RecordTestCase):
    def setUp(self):
        super().setUp()
        self.places, self.coded = make_places(), make_coded()

    def make(self, place, coded, places=()):
        obj = models.Relation.objects.create(
            name="One", raw_coded=coded, **dict.fromkeys(TO_ONE, place)
        )
        for name in TO_MANY:
            getattr(obj, name).set(places)
        obj.many_coded.set(self.coded if places else [])
        return obj

    def test_unchanged(self):
        for grouped in (False, True):
            for place, coded in zip(self.places[:3], self.coded):
                changed = override_settings(USE_THOUSAND_SEPARATOR=grouped)
                with self.subTest(place=place, grouped=grouped), changed:
                    obj = self.make(place, coded, self.places)
                    self.assert_untouched(obj)
                    obj.delete()

    def test_nothing_chosen(self):
        self.assert_untouched(self.make(None, None))

    def test_one_that_is_not_offered_any_more(self):
        # Django's saves it as none without a word. Here someone has to choose.
        obj = models.Relation.objects.create(name="One", only_open=self.places[3])
        self.assert_refused(obj, django=NOT_TRIED)
        theirs = self.outcome(self.django, obj)
        self.assertEqual(
            self.new_values(theirs), {f"records.Relation {obj.pk} only_open_id": None}
        )

    def test_another_one(self):
        obj = self.make(self.places[0], self.coded[0], self.places[:2])
        by_code = {"by_code", "searched_by_code", "raw_by_code"}
        for name in TO_ONE:
            stored = "c&d" if name in by_code else 1234
            # Django's box for an ID goes by the key all the same.
            typed = str(stored)
            with self.subTest(name=name):
                self.assert_saves(obj, {name: typed}, {f"{name}_id": stored})
        self.assert_saves(obj, {"raw_coded": "c d"}, {"raw_coded_id": "c d"})

    def test_others(self):
        obj = self.make(self.places[0], self.coded[0], self.places[:2])
        for name in TO_MANY:
            through = getattr(models.Relation, name).through
            gone = through.objects.get(relation=obj, place=1).pk
            for site in (self.backroom, self.django):
                sent = "2,1234" if name == "many_raw" else ["2", "1234"]
                with self.subTest(name=name, site=site):
                    found = self.effect_of(
                        lambda n=name, v=sent, s=site: self.save(obj, {n: v}, s)
                    )
                    label = through._meta.label
                    self.assertEqual(found.pop(f"{label} {gone}"), "deleted")
                    self.assertEqual(list(found.values()), ["added"])
                    self.assertTrue(next(iter(found)).startswith(label))

    def test_keys_that_are_quoted(self):
        for obj in self.coded:
            with self.subTest(key=obj.pk):
                self.assert_untouched(obj)
                self.assert_saves(obj, {"name": "New"}, {"name": "New"})


class FileTests(RecordTestCase):
    def setUp(self):
        super().setUp()
        self.use_own_media()

    def make(self, **fields):
        obj = models.Attachment(name="One", **fields)
        obj.file.save("ä b.txt", ContentFile(b"kept"))
        return obj

    def test_unchanged(self):
        self.assert_untouched(models.Attachment.objects.create(name="None"))
        self.assert_untouched(self.make())

    @skipUnless(Image, "Needs Pillow.")
    def test_picture(self):
        content = BytesIO()
        Image.new("RGB", (3, 2)).save(content, "PNG")
        obj = self.make()
        obj.picture.save("p.png", ContentFile(content.getvalue()))
        self.assert_untouched(obj)
        changes, stored = {"picture-clear": "on"}, {"width": None, "height": None}
        self.assert_saves(obj, changes, {"picture": "", **stored})

    def test_other_field(self):
        self.assert_saves(self.make(), {"name": "New"}, {"name": "New"})

    def test_cleared(self):
        self.assert_saves(self.make(), {"file-clear": "on"}, {"file": ""})

    def test_file_that_is_gone_from_the_disk(self):
        obj = self.make()
        obj.file.storage.delete(obj.file.name)
        self.assert_untouched(obj)


class ConditionalTests(RecordTestCase):
    """What the page hides stays as it was, until the field it depends on says so."""

    def make(self, **fields):
        obj = models.Conditional.objects.create(
            name="One",
            only_special=utc(2026, 1, 1, 5, 5, 5),
            only_high=Decimal("5.50"),
            below_b="deep",
            **fields,
        )
        obj.places.set(make_places())
        return obj

    def test_unchanged(self):
        self.assert_untouched(self.make(kind="a", only_b="kept"))

    def test_unchanged_and_shown(self):
        shown = {"kind": "b", "only_b": "yes", "is_special": True, "level": 2}
        self.assert_untouched(self.make(**shown))

    def test_shown_by_a_change(self):
        obj = self.make(kind="a", only_b="kept")
        self.assert_saves(obj, {"kind": "b"}, {"kind": "b"})


class HiddenTests(RecordTestCase):
    """Fields that aren't on the page, or can only be read there."""

    def make(self):
        obj = models.Hidden.objects.create(
            name="One",
            secret="s",
            data=b"\0\xff",
            read_only=" a\nb ",
            left_out=" kept ",
        )
        obj.extra_places.set(make_places())
        return obj

    def test_unchanged(self):
        self.assert_untouched(self.make())

    def test_sent_all_the_same(self):
        names = ["secret", "data", "read_only", "left_out", "extra_places"]
        self.assert_untouched_by(dict.fromkeys(names, "1"))

    def assert_untouched_by(self, changes):
        self.assert_saves(self.make(), changes, {})


class OwnTests(RecordTestCase):
    """Fields and boxes that a project made itself."""

    def make(self):
        obj = models.Own.objects.create(
            name="One",
            price=1250,
            flags="a,c",
            amount="1.5 l",
            shout="LOUD",
            german_day=datetime.date(2026, 5, 6),
            moment=utc(2026, 1, 1, 1, 1, 1),
        )
        places = make_places()
        obj.raw = places[2]
        obj.save()
        obj.places.set(places)
        return obj

    def test_unchanged(self):
        self.assert_untouched(self.make())
        self.assert_untouched(models.Own.objects.create(name="Empty"))

    def test_one_change(self):
        obj = self.make()
        for changes, stored in [
            ({"price": "0.99"}, {"price": 99}),
            ({"flags": ["b"]}, {"flags": "b"}),
            ({"amount_0": "2"}, {"amount": "2 l"}),
            ({"amount_1": "kg"}, {"amount": "1.5 kg"}),
            ({"shout": "new"}, {"shout": "NEW"}),
            ({"raw": "1"}, {"raw_id": 1}),
        ]:
            with self.subTest(changes=changes):
                self.assert_saves(obj, changes, stored)

    def test_date_with_a_format_of_its_own(self):
        # The browser's own date box always sends 2026-05-07, which was refused.
        obj, day = self.make(), datetime.date(2026, 5, 7)
        for text, django in {"2026-05-07": NOT_TRIED, "07.05.2026": SAME}.items():
            with self.subTest(text=text):
                self.assert_saves(
                    obj, {"german_day": text}, {"german_day": day}, django=django
                )
