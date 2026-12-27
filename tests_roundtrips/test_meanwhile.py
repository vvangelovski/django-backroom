"""Someone else changes a field while the form is open. Saving it unchanged keeps theirs."""

import datetime
import uuid
from decimal import Decimal
from unittest import skipUnless

from records import models

from tests.round_trips import differences, tables
from tests_roundtrips.base import RecordTestCase, make_coded, make_places, utc


class MeanwhileTests(RecordTestCase):
    def assert_theirs_stays(self, page, obj, field, value):
        address = self.address(self.backroom, page)
        opened = self.open_form(address)
        if obj._meta.get_field(field).many_to_many:
            getattr(obj, field).set(value)
        else:
            setattr(obj, field, value)
            obj.save()
        before = tables()
        self.send(address, opened)
        found = differences(before, tables())
        self.assertEqual(self.without_meant(found), {})

    def assert_all_stay(self, model, changes, **fixed):
        for field, (first, second) in changes.items():
            with self.subTest(model=model.__name__, field=field):
                is_many = model._meta.get_field(field).many_to_many
                own = {} if is_many else {field: first}
                obj = model.objects.create(**{"name": "One", **fixed, **own})
                if is_many:
                    getattr(obj, field).set(first)
                self.assert_theirs_stays(obj, obj, field, second)

    def test_text(self):
        changes = {
            "name": ("a", "b"),
            "long": ("a\nb", "c\nd"),
            "optional": ("a", None),
            "slug": ("a", "b"),
            "email": ("", "a@example.com"),
            "link": ("https://example.com", ""),
            "rich": ("<b>a</b>", "<i>b</i>"),
            "key": (None, uuid.UUID(int=3)),
            "address": ("::1", "10.0.0.1"),
        }
        self.assert_all_stay(models.Text, changes)

    def test_mixed_line_breaks(self):
        mixed = "a\nb\r\nc"
        for change in [(mixed, "a\nd"), ("a\nd", mixed), (mixed, "a\r\nb\nc")]:
            self.assert_all_stay(models.Text, {"long": change})

    def test_numbers_and_times(self):
        changes = {
            "whole": (1, 2),
            "big": (1, None),
            "real": (1.5, 1e30),
            "price": (Decimal(1), Decimal("2.10")),
            "yes": (True, False),
            "maybe": (None, True),
        }
        self.assert_all_stay(models.Number, changes)
        changes = {
            "day": (datetime.date(900, 1, 1), datetime.date(2026, 1, 1)),
            "hour": (datetime.time(1, 2, 3, 4), None),
            "at": (utc(2026, 1, 1, 1, 1, 1, 5), utc(2026, 2, 1, 1, 1, 1, 6)),
            "lasts": (datetime.timedelta(1), datetime.timedelta(2)),
        }
        self.assert_all_stay(models.Moment, changes)

    def test_choices(self):
        changes = {"level_or_none": (1, None), "colour": ("r", ""), "radio": ("r", "b")}
        self.assert_all_stay(models.Choice, changes, level=1)

    def test_relations(self):
        places, coded = make_places(), make_coded()
        one = "plain by_code searched searched_by_code raw raw_by_code radio one"
        many = "many many_two_lists many_searched many_raw many_ticked"
        self.assert_all_stay(
            models.Relation,
            {
                **dict.fromkeys(one.split(), places[:2]),
                **dict.fromkeys(many.split(), (places[:2], places[1:])),
                "raw_coded": coded[:2],
                "many_coded": (coded[:2], coded[2:]),
            },
        )

    def test_own_fields(self):
        places = make_places()
        changes = {
            "price": (100, 250),
            "flags": ("a", "b,c"),
            "amount": ("1 kg", "2 l"),
            "shout": ("A", "B"),
            "raw": places[:2],
            "places": (places[:1], places[1:]),
        }
        self.assert_all_stay(models.Own, changes)

    @skipUnless(models.HAS_JSON, "New in Django 3.1.")
    def test_json(self):
        changes = {"anything": (None, {"a": 1}), "always": ({"a": [1]}, {"a": [2]})}
        self.assert_all_stay(models.Json, changes)

    def test_rows(self):
        places = make_places()
        parent = models.Parent.objects.create(name="One")
        line = parent.lines.create(name="line", at=utc(2026, 1, 1))
        for field, value in {
            "name": "new",
            "amount": Decimal(5),
            "note": "a\nb\r\nc",
            "day": datetime.date(2020, 1, 1),
            "at": utc(2027, 1, 1),
            "place": places[1],
            "done": True,
            "places": places[:2],
        }.items():
            with self.subTest(field=field):
                self.assert_theirs_stays(parent, line, field, value)
