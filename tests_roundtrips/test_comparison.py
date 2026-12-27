"""
What ``tests/round_trips.py`` calls the same. To Python 1, 1.0 and True are equal, also deep
in a list, but in JSON they aren't.
"""

import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest import skipUnless

from django.test import SimpleTestCase
from records import models

from tests.round_trips import DIFFERENT, RoundTripMixin, comparable, differences
from tests_roundtrips.base import RecordTestCase

DIFFERENT_JSON = [
    ({"enabled": True}, {"enabled": 1}),
    ([{"flags": [False]}], [{"flags": [0]}]),
    ([1], [1.0]),
    ({"a": None}, {}),
    ([1, 2], [2, 1]),
    ([1], [1, 1]),
    ({"a": []}, {"a": {}}),
    ([None], [False]),
    ([1], ["1"]),
    (True, 1),
    (1, 1.0),
    (None, []),
]
SAME_JSON = [
    ({"a": 1, "b": [True]}, {"b": [True], "a": 1}),
    ([None, {}, [], False, 0, 0.0], [None, {}, [], False, 0, 0.0]),
    ({"a": {"b": ["x", 1.5]}}, {"a": {"b": ["x", 1.5]}}),
    (True, True),
    (None, None),
]


def snapshot(value):
    field = SimpleNamespace(attname="data")
    row = SimpleNamespace(data=value)
    return {"demo.Item": {1: {"data": comparable(field, row)}}}


class SnapshotTests(SimpleTestCase):
    def test_different_json(self):
        for pair in DIFFERENT_JSON:
            for old, new in (pair, pair[::-1]):
                with self.subTest(old=old, new=new):
                    before, after = snapshot(old), snapshot(new)
                    self.assertEqual(
                        repr(differences(before, after)),
                        repr(
                            {
                                "demo.Item 1 data": (
                                    (type(old).__name__, old),
                                    (type(new).__name__, new),
                                )
                            }
                        ),
                    )

    def test_same_json(self):
        for old, new in SAME_JSON:
            with self.subTest(old=old, new=new):
                self.assertEqual(differences(snapshot(old), snapshot(new)), {})

    def test_other_values(self):
        day = datetime.date(2026, 1, 2)
        money = [
            SimpleNamespace(amount=Decimal(a), currency="EUR") for a in ("1", "1.0")
        ]
        for old, new in [
            (Decimal("1.5"), Decimal("1.50")),
            ([Decimal("1.5"), day], [Decimal("1.50"), day]),
            (memoryview(b"a"), memoryview(b"a")),
            money,
        ]:
            with self.subTest(old=old):
                self.assertEqual(differences(snapshot(old), snapshot(new)), {})


class Simulated(RoundTripMixin, SimpleTestCase):
    """Takes what each admin has done from the test, instead of from a database."""

    def __init__(self, backroom, django=None):
        super().__init__()
        self.found = {self.backroom: backroom, self.django: django or backroom}

    def outcome(self, site, obj, changes=None, **options):
        return self.found[site]


def edit(old, new, key="records.Json 1 anything"):
    return {key: ((type(old).__name__, old), (type(new).__name__, new))}


@skipUnless(models.HAS_JSON, "New in Django 3.1.")
class ExpectedTests(SimpleTestCase):
    def setUp(self):
        self.obj = models.Json(pk=1, name="One")

    def test_different_json(self):
        for pair in DIFFERENT_JSON:
            for wanted, stored in (pair, pair[::-1]):
                with self.subTest(wanted=wanted, stored=stored):
                    wrong = Simulated(edit("old", stored))
                    with self.assertRaisesRegex(AssertionError, "Backroom, <Json"):
                        wrong.assert_saves(self.obj, {}, {"anything": wanted})

    def test_same_json(self):
        for wanted, stored in SAME_JSON:
            with self.subTest(wanted=wanted):
                Simulated(edit("old", stored)).assert_saves(
                    self.obj, {}, {"anything": wanted}
                )

    def test_message_names_field_and_types(self):
        wrong = Simulated(edit({"v": 0}, {"v": 1}))
        with self.assertRaises(AssertionError) as caught:
            wrong.assert_saves(self.obj, {}, {"anything": {"v": True}})
        self.assertIn(
            "records.Json 1 anything['v']: expected True (bool), got 1 (int)",
            str(caught.exception),
        )

    def test_message_when_nothing_should_change(self):
        wrong = Simulated(edit({"v": [True]}, {"v": [1]}))
        with self.assertRaises(AssertionError) as caught:
            wrong.assert_untouched(self.obj)
        self.assertIn(
            "records.Json 1 anything['v'][0]: expected True (bool), got 1 (int)",
            str(caught.exception),
        )

    def test_django(self):
        right, wrong = edit({"v": 0}, {"v": True}), edit({"v": 0}, {"v": 1})
        expected = {"anything": {"v": True}}
        with self.assertRaisesRegex(AssertionError, "Django, <Json"):
            Simulated(right, wrong).assert_saves(self.obj, {}, expected)
        # Named as different, and it is.
        Simulated(right, wrong).assert_saves(self.obj, {}, expected, django=DIFFERENT)
        with self.assertRaisesRegex(AssertionError, "Django is right now"):
            Simulated(right).assert_saves(self.obj, {}, expected, django=DIFFERENT)

    def test_json_in_another_row(self):
        key = "records.Json 2 anything"
        wrong = Simulated(edit([0], [1], key))
        with self.assertRaisesRegex(AssertionError, "Json 2 anything"):
            wrong.assert_saves(self.obj, {}, {key: [True]})

    def test_refused_added_and_deleted(self):
        with self.assertRaisesRegex(AssertionError, "refused 200"):
            Simulated("refused 200").assert_saves(self.obj, {}, {"anything": 1})
        rows = {"records.Json 2": "added", "records.Json 3": "deleted"}
        Simulated(rows).assert_saves(self.obj, {}, rows)


class ExpectedOtherTests(SimpleTestCase):
    def test_numbers_may_be_written_shorter(self):
        obj = models.Number(pk=1, name="One")
        key = "records.Number 1 price"
        Simulated(edit(Decimal(1), Decimal("2.00"), key)).assert_saves(
            obj, {}, {"price": 2}
        )


@skipUnless(models.HAS_JSON, "New in Django 3.1.")
class StoredTests(RecordTestCase):
    """The same through a form and the database."""

    def test_change_of_type(self):
        for old, sent, new in [
            ({"v": True}, '{"v": 1}', {"v": 1}),
            ({"v": 0}, '{"v": false}', {"v": False}),
            ([1], "[1.0]", [1.0]),
        ]:
            with self.subTest(old=old, new=new):
                obj = models.Json.objects.create(name="One", anything=old)
                self.assert_saves(obj, {"anything": sent}, {"anything": new})
                with self.assertRaises(AssertionError):
                    self.assert_saves(obj, {"anything": sent}, {"anything": old})

    def test_unchanged(self):
        value = {"b": [None, {}, [], False, 0, 0.0], "a": {"c": [True, 1, 1.0]}}
        self.assert_untouched(models.Json.objects.create(name="One", anything=value))
