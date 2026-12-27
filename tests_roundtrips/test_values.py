"""Every kind of field, with the values that are the hardest to bring back unchanged."""

import datetime
import functools
import uuid
from decimal import Decimal
from unittest import skipUnless

from django import forms
from django.contrib import admin
from django.test import RequestFactory, override_settings
from django.utils import translation
from records import models

from backroom.replacing import replace_widgets
from backroom.widgets import NumberInput
from tests.round_trips import DIFFERENT, NOT_TRIED
from tests_roundtrips.base import RecordTestCase, utc

TEXTS = {
    "name": ["x", "<b>&amp;\"'", "e\u0301 עברית 🎉", "a\tb", "a\u00a0b", "\u200b"],
    "long": ["", "a\r\nb", "</textarea><b>", "a\u2028b", "&lt;"],
    "optional": [None, "0", "None"],
    "unique_or_none": [None, "x"],
    "slug": ["", "ünï-cødé", "a" * 50],
    "email": ["", "A.B+c@Example.COM"],
    "link": ["", "http://example.com", "https://example.com/a%20b?q=ä#x"],
    "rich": ["", "<div>a</div>", "<table><tr><td>x</td></tr></table>"],
    "key": [None, uuid.UUID(int=5)],
    "address": [None, "10.0.0.1", "::1"],
}
NUMBERS = {
    "whole": [None, 0, -1, 1234, 1234567, -1000, 999999, -2147483648],
    "small": [0, 32767],
    "big": [2**62, -1000],
    "positive": [0, 1250],
    "real": [0.0, 0.1, 1 / 3, 1e-7, 1e22, 1234.567, 1e16, -1234.125, 1000.0],
    "price": [
        Decimal(value) for value in ("0", "0.10", "1234.50", "-1234567.05", "1250")
    ],
    "weight": [
        Decimal(value) for value in ("0.001", "1.234", "1234.567", "1234.5", "1000")
    ],
    "yes": [True, False],
    "maybe": [None, True, False],
}
MOMENTS = {
    "day": [
        None,
        *(datetime.date(*d) for d in [(2026, 2, 28), (900, 1, 1), (1, 1, 1)]),
    ],
    "hour": [None, datetime.time(0, 0), datetime.time(12, 30, 45)],
    "at": [
        None,
        utc(2026, 12, 24, 12, 0),
        utc(2026, 12, 24, 12, 0, 30),
        utc(1900, 1, 1),
        utc(2026, 3, 29, 1, 0),  # The hour that was skipped has just ended.
    ],
    "lasts": [
        None,
        datetime.timedelta(0),
        datetime.timedelta(days=-1, seconds=5),
        datetime.timedelta(days=400, microseconds=5),
    ],
}
CHOICES = {
    "level_or_none": [None, 2],
    "colour": ["", "b"],
    "colour_or_none": [None, "b"],
    "radio": ["y"],
    "radio_or_none": ["", "b"],
}
JSON = {
    "anything": [
        *(None, {}, [], "", 0, False, "a\nb", 1e100, 12345678901234567890),
        {"b": 1, "a": [1, 2.0, None]},
        {"é": "</textarea>"},
    ],
    "always": [{}, {"a": "x\r\ny"}],
}


class UnchangedTests(RecordTestCase):
    """Open, save, and every table is as it was. Django's admin does the same."""

    def test_text(self):
        self.each(self.assert_untouched, models.Text, TEXTS)

    def test_unix_line_breaks(self):
        values = {"long": ["a\nb", "a\n\n\tb"], "rich": ["<p>a</p>\n<p>b</p>"]}
        # Django's writes "\r\n".
        check = functools.partial(self.assert_untouched, django=DIFFERENT)
        self.each(check, models.Text, values)

    def test_mixed_line_breaks(self):
        values = {
            "long": ["a\nb\r\nc", "a\r\nb\nc", "a\rb", "a\r\n\n\rb"],
            "rich": ["<p>a</p>\n<p>b</p>\r\n<p>c</p>"],
        }
        # Django's writes "\r\n".
        check = functools.partial(self.assert_untouched, django=DIFFERENT)
        self.each(check, models.Text, values)

    def test_numbers(self):
        self.each(self.assert_untouched, models.Number, NUMBERS)

    def test_dates_and_times(self):
        self.each(self.assert_untouched, models.Moment, MOMENTS)

    def test_choices(self):
        self.each(self.assert_untouched, models.Choice, CHOICES, level=1)

    @skipUnless(models.HAS_JSON, "New in Django 3.1.")
    def test_json(self):
        self.each(self.assert_untouched, models.Json, JSON)

    @override_settings(USE_TZ=False)
    def test_without_time_zones(self):
        times = [(2026, 10, 25, 2, 30), (2026, 3, 29, 2, 30), (900, 3, 29, 2, 30)]
        values = {"at": [datetime.datetime(*time) for time in times]}
        self.each(self.assert_untouched, models.Moment, values)


class ParityLimitTests(RecordTestCase):
    """
    What a form can't hold is lost in Django's admin and in Backroom alike. If one of
    these changes, so should docs/project/contributing.md.
    """

    def assert_becomes(self, model, field, stored, becomes):
        with self.subTest(field=field, stored=stored):
            obj = model.objects.create(**{"name": "One", field: stored})
            self.assert_saves(obj, None, {field: becomes})

    def test_text(self):
        for field, stored, becomes in [
            ("name", " padded ", "padded"),
            ("optional", "", None),
            ("unique_or_none", "", None),
            ("long", "\r\n  in  \r\n", "in"),
            # The line breaks around it go, the one in it stays.
            ("long", "\r\na\r\nb\n", "a\r\nb"),
        ]:
            self.assert_becomes(models.Text, field, stored, becomes)

    def test_parts_of_a_second(self):
        hour, at = datetime.time(12, 0, 5, 123456), utc(2026, 12, 24, 12, 0, 30, 123456)
        for field, stored in {"hour": hour, "at": at}.items():
            becomes = stored.replace(microsecond=0)
            self.assert_becomes(models.Moment, field, stored, becomes)

    def test_hour_that_comes_twice(self):
        # When summer time ends, 02:30 doesn't say which one it is. Better to ask.
        for time in [utc(2026, 10, 25, 0, 30), utc(2026, 10, 25, 1, 30)]:
            obj = models.Moment.objects.create(name="One", at=time)
            self.assert_refused(obj)


class ChangedTests(RecordTestCase):
    """One box is changed: that value is stored, and nothing else is."""

    def assert_change(self, model, field, typed, stored, django=None, **others):
        sent = typed if isinstance(typed, dict) else {field: typed}
        with self.subTest(field=field, typed=typed):
            obj = model.objects.create(**{"name": "One", **others})
            options = {"django": django} if django else {}
            self.assert_saves(obj, sent, {field: stored}, **options)

    def test_text(self):
        others = {
            "long": "a\r\nb",
            "slug": "old",
            "email": "a@example.com",
            "link": "https://example.com",
            "rich": "<table><tr><td>x</td></tr></table>",
            "key": uuid.UUID(int=5),
            "address": "::1",
        }
        for field, typed, stored in [
            ("name", "é <b>", "é <b>"),
            ("long", "one\r\ntwo", "one\r\ntwo"),
            ("optional", "x", "x"),
            ("slug", "new", "new"),
            ("email", "", ""),
            ("link", "https://example.com/b", "https://example.com/b"),
            ("rich", "<div>new</div>", "<div>new</div>"),
            ("key", str(uuid.UUID(int=6)), uuid.UUID(int=6)),
            ("address", "", None),
        ]:
            self.assert_change(models.Text, field, typed, stored, **others)

    def test_a_line_added_to_text_with_unix_line_breaks(self):
        obj = models.Text.objects.create(name="One", long="a\nb")
        changes = {"long": "a\r\nb\r\nc"}
        self.assert_saves(obj, changes, {"long": "a\nb\nc"}, django=DIFFERENT)

    def test_a_change_beside_text_with_mixed_line_breaks(self):
        obj = models.Text.objects.create(name="One", long="a\nb\r\nc")
        self.assert_saves(obj, {"name": "Two"}, {"name": "Two"}, django=DIFFERENT)

    def test_a_change_to_text_with_mixed_line_breaks(self):
        # There's no telling which line is which any more, so all get the usual kind.
        obj = models.Text.objects.create(name="One", long="a\nb\r\nc")
        for typed in ["a\r\nb\r\nd", "a\r\nb", "c\r\nb\r\na", "a\r\n\r\nb\r\nc", ""]:
            with self.subTest(typed=typed):
                self.assert_saves(obj, {"long": typed}, {"long": typed})

    def test_numbers(self):
        others = {
            "whole": 1234,
            "big": 2**62,
            "real": 1 / 3,
            "price": Decimal("1234.50"),
            "weight": Decimal("1.234"),
            "yes": True,
            "maybe": True,
        }
        for field, typed, stored in [
            ("whole", "-1250", -1250),
            ("whole", "", None),
            ("big", str(2**61), 2**61),
            ("real", "0.25", 0.25),
            ("price", "99.90", Decimal("99.90")),
            ("weight", "2.345", Decimal("2.345")),
            ("yes", None, False),
            ("maybe", "unknown", None),
        ]:
            self.assert_change(models.Number, field, typed, stored, **others)

    def test_dates_and_times(self):
        others = {
            "day": datetime.date(900, 1, 1),
            "hour": datetime.time(12, 30, 45),
            "at": utc(2026, 12, 24, 12, 0, 30),
            "lasts": datetime.timedelta(days=400, microseconds=5),
        }
        for field, typed, stored in [
            ("day", "2026-02-28", datetime.date(2026, 2, 28)),
            ("hour", "08:15", datetime.time(8, 15)),
            ("at", {"at_1": "08:15:01"}, utc(2026, 12, 24, 7, 15, 1)),
            ("at", {"at_0": "", "at_1": ""}, None),
            ("lasts", "1 00:00:00", datetime.timedelta(days=1)),
        ]:
            self.assert_change(models.Moment, field, typed, stored, **others)

    def test_choices(self):
        others = {"level": 1, "level_or_none": 2, "colour": "b", "radio": "y"}
        for field, typed, stored in [
            ("level", "2", 2),
            ("level_or_none", "", None),
            ("colour", "", ""),
            ("colour_or_none", "r", "r"),
            ("radio", "b", "b"),
        ]:
            self.assert_change(models.Choice, field, typed, stored, **others)


class LanguageTests(RecordTestCase):
    """Boxes that write numbers and dates as the language does."""

    languages = ["en", "de", "fr", "mk", "de-ch", "hi", "es", "he", "pt-br", "nl"]

    def in_each_language(self, check):
        for language in self.languages:
            for grouped in (False, True):
                changed = override_settings(
                    LANGUAGE_CODE=language, USE_THOUSAND_SEPARATOR=grouped
                )
                case = self.subTest(language=language, grouped=grouped)
                with case, changed, translation.override(language):
                    check()

    def test_unchanged(self):
        # Django's own boxes lose some of these, such as 1250 in English.
        moments = {
            "day": [datetime.date(2026, 2, 28)],
            "at": [utc(2026, 12, 24, 12, 0, 30)],
            "lasts": [datetime.timedelta(hours=30)],
        }
        plain = {"whole": [1234567], "weight": [Decimal("1234.567")]}
        objects = [
            *self.in_few(models.LocalNumber, NUMBERS),
            *self.in_few(models.BoxedNumber, NUMBERS),
            *self.in_few(models.Moment, moments),
            *self.in_few(models.Number, plain),
        ]

        def check():
            for obj in objects:
                self.assert_untouched(obj, django=NOT_TRIED)

        self.in_each_language(check)

    @override_settings(LANGUAGE_CODE="de", USE_THOUSAND_SEPARATOR=True)
    def test_whole_thousands_in_german(self):
        # -1.000 was read as -1, and 1.250 was refused.
        obj = models.LocalNumber.objects.create(name="One", whole=-1000, big=1250)
        self.assertEqual(
            self.open_form(self.address(self.backroom, obj))["whole"], ["-1.000"]
        )
        self.assert_untouched(obj)
        self.assert_saves(obj, {"name": "Neu"}, {"name": "Neu"})
        self.assert_saves(obj, {"whole": "2.500"}, {"whole": 2500})

    def test_decimals_in_boxes_for_numbers(self):
        # In German, 1.234,567 was saved as 1234567.
        def check():
            for text in ("1234.567", "-1234.567", "1234.000", "1234567.891", "0.125"):
                obj = models.BoxedNumber.objects.create(
                    name="One",
                    weight=Decimal(text),
                    price=Decimal("-1234.50"),
                    real=text,
                )
                self.assert_untouched(obj, django=NOT_TRIED)
                changes = {"name": "Neu"}
                self.assert_saves(obj, changes, changes, django=NOT_TRIED)

        self.in_each_language(check)

    @override_settings(LANGUAGE_CODE="de", USE_THOUSAND_SEPARATOR=True)
    def test_decimals_in_german(self):
        obj = models.BoxedNumber.objects.create(
            name="One", whole=1250, weight=Decimal("1234.567"), price=5, real=1234.567
        )
        with translation.override("de"):
            request = RequestFactory().get("/")
            request.user = self.user
            form = admin.site._registry[type(obj)].get_form(request)(instance=obj)
            self.assertIs(type(form.fields["weight"].widget), forms.NumberInput)
            replace_widgets(form)
            self.assertIs(type(form.fields["weight"].widget), NumberInput)
        shown = self.open_form(self.address(self.backroom, obj))
        self.assertEqual(shown["weight"], ["1.234,567"])
        self.assertEqual(shown["real"], ["1.234,567"])
        for field, typed, stored in [
            ("weight", "1.234,568", Decimal("1234.568")),
            ("weight", "-1.234,567", Decimal("-1234.567")),
            ("weight", "1.234,000", Decimal(1234)),
            ("weight", "1234,568", Decimal("1234.568")),
            ("weight", "1 234,568", Decimal("1234.568")),
            ("weight", "1.234,568 €", Decimal("1234.568")),
            ("weight", "1,234.568", Decimal("1234.568")),
            ("weight", "1234,5", Decimal("1234.5")),
            ("weight", "1234.5", Decimal("1234.5")),
            ("weight", "1.234", Decimal(1234)),
            ("price", "1.234,50", Decimal("1234.50")),
            ("real", "1.234,568", 1234.568),
            ("whole", "2.500", 2500),
            ("whole", "2.500,000", 2500),
        ]:
            with self.subTest(field=field, typed=typed):
                self.assert_saves(
                    obj, {field: typed}, {field: stored}, django=NOT_TRIED
                )
        for typed in ("1.234,5678", "1.2.3,4,5", "1,2.3,4"):
            with self.subTest(refused=typed):
                self.assert_refused(obj, {"weight": typed}, django=NOT_TRIED)
        values = {**shown, "weight": ["1.234,567"], "name": [""]}
        response = self.client.post(self.address(self.backroom, obj), values)
        self.assertContains(response, 'value="1.234,567"', count=2, status_code=422)

    @override_settings(LANGUAGE_CODE="de", USE_THOUSAND_SEPARATOR=True)
    def test_decimals_in_several_boxes(self):
        """What a box makes of a number depends on the field that reads it."""

        class Pair(forms.MultiWidget):
            def decompress(self, value):
                return value or [None, None]

        class PairField(forms.MultiValueField):
            def __init__(self, inner, outer):
                parts = [forms.DecimalField(localize=inner) for _ in range(2)]
                widget = Pair([forms.NumberInput(), forms.NumberInput()])
                super().__init__(parts, widget=widget, localize=outer)

            def compress(self, values):
                return values

        pair = [Decimal("1234.567"), Decimal("-1234.000")]
        for inner, outer in [(True, True), (False, True), (False, False)]:
            with self.subTest(inner=inner, outer=outer), translation.override("de"):

                class PairForm(forms.Form):
                    pair = PairField(inner, outer)

                form = PairForm(initial={"pair": pair})
                replace_widgets(form)
                boxes = form["pair"].subwidgets[0].data["subwidgets"]
                sent = {box["name"]: box["value"] for box in boxes}
                self.assertEqual(sent["pair_0"], "1.234,567" if outer else "1234.567")
                form = PairForm(sent, initial={"pair": pair})
                replace_widgets(form)
                self.assertIsInstance(
                    form.fields["pair"].widget.widgets[0], NumberInput
                )
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["pair"], pair)
                self.assertEqual(form.changed_data, [])
