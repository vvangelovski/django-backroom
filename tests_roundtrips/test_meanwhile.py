"""Someone else changes a field while the form is open. Saving it unchanged keeps theirs."""

import datetime
import re
import uuid
from decimal import Decimal
from unittest import skipUnless

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from records import models

from tests.round_trips import Refused, differences, filled_in, tables, with_changes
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


class ThirdEditTests(RecordTestCase):
    """
    Someone else saves while a conflict is on the screen. Saving again replaces what was
    shown there, and not what was stored since.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        people = [
            get_user_model().objects.create_superuser(name, password="pw")
            for name in ("alice", "bob", "carol")
        ]
        cls.alice, cls.bob, cls.carol = people

    def setUp(self):
        self.clients = {}
        for person in (self.alice, self.bob, self.carol):
            self.clients[person] = Client()
            self.clients[person].force_login(person)

    def open_as(self, person, obj):
        self.client = self.clients[person]
        return self.open_form(self.address(self.backroom, obj))

    def send_as(self, person, obj, values, changes=None):
        self.client = self.clients[person]
        address = self.address(self.backroom, obj)
        return self.send(address, with_changes(values, changes), "_save")

    def asked(self, person, obj, values, changes=None):
        """The page with the question, once it's certain that nothing was stored."""
        before, entries = tables(), self.entries(person, obj)
        with self.assertRaises(Refused) as caught:
            self.send_as(person, obj, values, changes)
        self.assertEqual(differences(before, tables()), {})
        self.assertEqual(self.entries(person, obj), entries)
        response = caught.exception.response
        self.assertEqual(response.status_code, 422)
        return response

    def entries(self, person, obj):
        """How often this person changed it, by the change log."""
        return LogEntry.objects.filter(user=person, object_id=str(obj.pk)).count()

    def assert_asks(self, response, *expected):
        """It names these, with what's stored now: ``(label, value)``."""
        found = [
            (str(label), getattr(value, "content", value))
            for label, value in response.context["conflicts"]
        ]
        self.assertEqual(found, list(expected))
        for label, value in expected:
            text = f"<li>{label[0].upper()}{label[1:]}: {value}</li>"
            self.assertContains(response, text, status_code=422, html=True)

    def test_same_field(self):
        text = models.Text.objects.create(name="A", slug="untouched")
        form = self.open_as(self.alice, text)
        self.send_as(self.bob, text, self.open_as(self.bob, text), {"name": "B"})

        page = self.asked(self.alice, text, form, {"name": "C"})
        self.assert_asks(page, ("name", "B"))
        form = filled_in(page)
        self.assertEqual(form["name"], ["C"])

        self.send_as(self.carol, text, self.open_as(self.carol, text), {"name": "D"})
        page = self.asked(self.alice, text, form)
        self.assert_asks(page, ("name", "D"))
        form = filled_in(page)
        self.assertEqual(form["name"], ["C"])
        text.refresh_from_db()
        self.assertEqual(text.name, "D")

        self.send_as(self.alice, text, form)
        text.refresh_from_db()
        self.assertEqual((text.name, text.slug), ("C", "untouched"))
        self.assertEqual(self.entries(self.alice, text), 1)

    def test_no_third_edit(self):
        text = models.Text.objects.create(name="A")
        form = self.open_as(self.alice, text)
        self.send_as(self.bob, text, self.open_as(self.bob, text), {"name": "B"})
        page = self.asked(self.alice, text, form, {"name": "C"})
        self.send_as(self.alice, text, filled_in(page))
        text.refresh_from_db()
        self.assertEqual(text.name, "C")
        self.assertEqual(self.entries(self.alice, text), 1)

    def test_another_field(self):
        text = models.Text.objects.create(name="A", slug="old")
        form = self.open_as(self.alice, text)
        self.send_as(self.bob, text, self.open_as(self.bob, text), {"name": "B"})
        page = self.asked(self.alice, text, form, {"name": "C"})
        self.send_as(self.carol, text, self.open_as(self.carol, text), {"slug": "new"})
        self.send_as(self.alice, text, filled_in(page))
        text.refresh_from_db()
        self.assertEqual((text.name, text.slug), ("C", "new"))
        self.assertEqual(self.entries(self.alice, text), 1)

    def test_a_row(self):
        parent = models.Parent.objects.create(name="Parent")
        other = parent.lines.create(name="other", note="Kept", at=utc(2026, 1, 1))
        line = parent.lines.create(name="line", note="A", at=utc(2026, 1, 1))

        def box(form):
            """The name of its note, wherever the row is on the page."""
            (row,) = [
                name[: -len("id")]
                for name, value in form.items()
                if re.fullmatch(r"lines-\d+-id", name) and value == [str(line.pk)]
            ]
            return f"{row}note"

        def save(person, note):
            form = self.open_as(person, parent)
            self.send_as(person, parent, form, {box(form): note})

        form = self.open_as(self.alice, parent)
        save(self.bob, "B")
        page = self.asked(self.alice, parent, form, {box(form): "C", "name": "Mine"})
        self.assert_asks(page, ("Line line", "Note B"))
        form = filled_in(page)
        self.assertEqual((form[box(form)], form["name"]), (["C"], ["Mine"]))

        save(self.carol, "D")
        page = self.asked(self.alice, parent, form)
        self.assert_asks(page, ("Line line", "Note D"))
        form = filled_in(page)
        self.assertEqual((form[box(form)], form["name"]), (["C"], ["Mine"]))
        line.refresh_from_db()
        parent.refresh_from_db()
        self.assertEqual((line.note, parent.name), ("D", "Parent"))

        before = tables()
        self.send_as(self.alice, parent, form)
        self.assertEqual(
            self.new_values(differences(before, tables())),
            {
                f"records.Line {line.pk} note": "C",
                f"records.Parent {parent.pk} name": "Mine",
            },
        )
        self.assertEqual(set(parent.lines.all()), {other, line})
        self.assertEqual(self.entries(self.alice, parent), 1)


class UnseenEditTests(RecordTestCase):
    """
    The form comes back for another reason, and doesn't tell that someone else saved.
    Saving again asks then, and what the user never touched stays as it's stored.
    """

    def comes_back(self, address, values, changes):
        with self.assertRaises(Refused) as caught:
            self.send(address, with_changes(values, changes), "_save")
        return caught.exception.response

    def test_a_mistake_in_the_list(self):
        listed = models.Listed.objects.create(name="One", text="A", amount=1)
        address = self.address(self.backroom, listed, "changelist")
        for typed, stored in {"A": "B", "C": "C"}.items():
            with self.subTest(typed=typed):
                models.Listed.objects.update(text="A", amount=1)
                form = self.open_form(address)
                models.Listed.objects.update(text="B")
                changes = {"form-0-text": typed, "form-0-amount": "x"}
                page = self.comes_back(address, form, changes)
                self.assertNotContains(page, "Someone changed", status_code=422)
                form, changes = filled_in(page), {"form-0-amount": "2"}
                if typed == "C":
                    page = self.comes_back(address, form, changes)
                    self.assertContains(
                        page, "Someone changed this to “B”", status_code=422
                    )
                    form = filled_in(page)
                self.send(address, with_changes(form, changes), "_save")
                listed.refresh_from_db()
                self.assertEqual((listed.text, listed.amount), (stored, 2))

    def test_removing_your_own_access(self):
        address = self.address(self.backroom, self.user)
        form = self.open_form(address)
        get_user_model().objects.update(first_name="B")
        changes = {"first_name": "C", "is_superuser": None}
        page = self.comes_back(address, form, changes)
        self.assertTrue(page.context["confirm_lockout"])
        page = self.comes_back(address, filled_in(page), {"_lockout": "1"})
        ((label, value),) = page.context["conflicts"]
        self.assertEqual((label, value.content), ("first name", "B"))
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.is_superuser), ("B", True))
        self.send(address, {**filled_in(page), "_lockout": ["1"]}, "_save")
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.is_superuser), ("C", False))

    def test_rights_that_were_taken_away(self):
        clerk = get_user_model().objects.create_user("clerk", is_staff=True)
        self.client.force_login(clerk)
        rows = {"view_ordered", "change_ordered"}
        for left in (set(), {"view_ordered"}):
            for typed, stored in {"A": "B", "C": "C"}.items():
                with self.subTest(left=left, typed=typed):
                    self.allow(clerk, "view_parent", "change_parent", *rows)
                    parent = models.Parent.objects.create(name="A")
                    parent.ordered.create(name="row")
                    address = self.address(self.backroom, parent)
                    form = self.open_form(address)
                    self.allow(clerk, "view_parent", "change_parent", *left)
                    models.Parent.objects.filter(pk=parent.pk).update(name="B")
                    page = self.comes_back(address, form, {"name": typed})
                    self.assertEqual(page.context["refused"], ["Ordereds"])
                    if typed == "C":
                        page = self.comes_back(address, filled_in(page), {})
                        ((label, value),) = page.context["conflicts"]
                        self.assertEqual((label, value.content), ("name", "B"))
                    self.send(address, filled_in(page), "_save")
                    parent.refresh_from_db()
                    self.assertEqual(parent.name, stored)

    @staticmethod
    def allow(user, *codenames):
        user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
