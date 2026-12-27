"""Fields that only PostgreSQL has."""

import datetime
from decimal import Decimal
from unittest import skipUnless

from django.db import connection
from records import models

from tests.round_trips import DIFFERENT, NOT_TRIED
from tests_roundtrips.base import RecordTestCase, utc

IS_POSTGRES = connection.vendor == "postgresql"
if IS_POSTGRES:
    try:
        from django.db.backends.postgresql.psycopg_any import (
            DateRange,
            DateTimeTZRange,
            NumericRange,
        )
    except ImportError:  # Before Django 4.2.
        from psycopg2.extras import DateRange, DateTimeTZRange, NumericRange


@skipUnless(IS_POSTGRES, "Set PGDATABASE.")
class PostgresTests(RecordTestCase):
    def make(self, **fields):
        usual = {"name": "One", "words": ["w"], "words_or_none": [], "store": {}}
        obj = models.Several.objects.create(**{**usual, **fields})
        # A row that nobody touches, with a comma in one of its items.
        models.SeveralRow.objects.create(several=obj, name="row", words=["a, b"])
        return obj

    def assert_all(self, check, values, **options):
        for field, stored in values:
            with self.subTest(field=field, stored=stored):
                check(self.make(**{field: stored}), **options)

    def test_arrays(self):
        values = [
            ("words", ["a"]),
            ("words", ['"q"', "[1]", "\\", "{}", "null", '["x"]']),
            ("words_or_none", ["a", "b"]),
            ("words_or_none", []),
            ("numbers", [1, -2, 1234567]),
            ("numbers", [0]),
            ("prices", [Decimal("1234.567"), Decimal("0.001")]),
            ("days", [datetime.date(2026, 1, 2), datetime.date(900, 1, 2)]),
            ("chosen", ["b", "a", "a"]),
        ]
        self.assert_all(self.assert_untouched, values)

    def test_arrays_with_commas_and_line_breaks(self):
        # Django has one box for all the items, and splits it at each comma.
        values = [
            ("words", ["a, b", "c"]),
            ("pairs", [[1, 2], [3, 4]]),
            ("words_or_none", ["a,b"]),
            ("words_or_none", ["one, two", "three"]),
            ("words_or_none", ["a\nb", "c"]),
            ("words_or_none", ["a\r\nb", "c, d"]),
        ]
        self.assert_all(self.assert_untouched, values, django=DIFFERENT)

    def test_a_change_in_an_array(self):
        obj = self.make(words_or_none=["one, two", "three\nlines"])
        for field, sent, stored in [
            ("words", ["", "x", "y"], ["x", "y"]),
            ("words", ["", "red, blue"], ["red", "blue"]),
            ("words", [""], []),
            ("numbers", ["", "5"], [5]),
            (
                "words_or_none",
                ["", "one, two", "3\r\nlines", "4, 5"],
                ["one, two", "3\nlines", "4, 5"],
            ),
        ]:
            with self.subTest(field=field, sent=sent):
                self.assert_saves(obj, {field: sent}, {field: stored}, django=NOT_TRIED)

    def test_empty_item_that_is_not_allowed(self):
        self.assert_refused(self.make(words=["a", "", "b"]))

    def test_others(self):
        models.SeveralRow.objects.all().delete()
        values = [
            ("store", {}),
            ("store", {"a": "1", "b": None, "é": "x\ny"}),
            ("numbers_between", None),
            ("numbers_between", NumericRange(1, 5)),
            ("numbers_between", NumericRange(None, 5)),
            ("prices_between", NumericRange(Decimal("1.5"), Decimal("2.5"))),
            (
                "days_between",
                DateRange(datetime.date(2026, 1, 1), datetime.date(2026, 2, 1)),
            ),
            (
                "times_between",
                DateTimeTZRange(utc(2026, 1, 1, 1, 1, 1), utc(2026, 1, 2)),
            ),
            ("times_between", DateTimeTZRange(utc(2026, 1, 1), None)),
        ]
        self.assert_all(self.assert_untouched, values, django=NOT_TRIED)

    def test_what_a_form_can_not_hold(self):
        """As in Django's admin. See docs/project/contributing.md."""
        for field, stored, becomes in [
            ("words_or_none", None, []),
            ("store", None, {}),
            ("numbers_between", NumericRange(None, None), None),
            ("numbers_between", NumericRange(empty=True), None),
            ("words", [" padded "], ["padded"]),
            (
                "prices_between",
                NumericRange(Decimal("1.5"), Decimal("2.5"), "[]"),
                NumericRange(Decimal("1.5"), Decimal("2.5"), "[)"),
            ),
        ]:
            with self.subTest(field=field, stored=stored):
                obj = self.make(**{field: stored})
                self.assert_saves(obj, None, {field: becomes})
