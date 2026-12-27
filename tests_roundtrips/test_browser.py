"""The same in a browser, for whatever a script has a hand in before it's sent."""

import datetime
import uuid
from decimal import Decimal
from unittest import skipUnless
from urllib.parse import parse_qs

from django.core.files.base import ContentFile
from django.db import connection
from django.test import override_settings, tag
from django.utils import translation
from records import models

from tests.e2e.browser import BrowserTestCase
from tests.round_trips import RoundTripMixin, differences, tables
from tests_roundtrips.base import RecordMixin, make_coded, make_places, utc


@tag("browsers")
class BrowserTests(RecordMixin, RoundTripMixin, BrowserTestCase):
    def setUp(self):
        self.use_own_media()
        super().setUp()

    def open(self, obj, page="change"):
        self.page.goto(self.address(self.backroom, obj, page))

    def save_page(self, button="Save and continue editing"):
        """What it changes in the database, as ``new_values()`` has it."""
        with self.lock:
            before = tables(self.ignored_tables)
        old = self.page.locator("form[data-controller~=br-unsaved]").element_handle()
        self.page.get_by_role("button", name=button, exact=True).click()
        if button != "Save changes":  # In a list, which is loaded as a whole.
            self.page.wait_for_function("form => !form.isConnected", arg=old)
        # A form that was refused changes nothing either.
        self.expect(self.page.locator(".br-message-success")).to_be_visible()
        with self.lock:
            found = differences(before, tables(self.ignored_tables))
        return self.new_values(self.without_meant(found))

    def assert_unchanged(self, *objects):
        for obj in objects:
            with self.subTest(obj=repr(obj)):
                self.open(obj)
                self.assertEqual(self.save_page(), {})

    def key(self, obj, field=""):
        return f"{obj._meta.label} {obj.pk} {field}".strip()

    # Saved as they are

    def test_values(self):
        rich = {
            "table": "<table><tbody><tr><td>x</td></tr></tbody></table>",
            "headings": "<h2>One</h2>\n<p>Two <u>three</u></p>",
            "ours": "<div>One<br><strong>two</strong></div>",
        }
        self.assert_unchanged(
            models.Text.objects.create(
                name="é & <b>",
                long="a\nb\n\n  c",
                slug="ünï",
                email="A.B@Example.COM",
                link="https://example.com/ä?q=a%20b",
                key=uuid.UUID(int=5),
                address="::1",
            ),
            models.Text.objects.create(name="CRLF", long="a\r\nb"),
            *(models.Text.objects.create(name=n, rich=h) for n, h in rich.items()),
            models.Number.objects.create(
                name="Numbers",
                whole=-1000,
                big=2**62,
                real=1 / 3,
                price=Decimal("1234.50"),
                weight=Decimal("1.234"),
                yes=True,
            ),
            models.Moment.objects.create(
                name="Moments",
                day=datetime.date(900, 1, 1),
                hour=datetime.time(12, 30, 45),
                at=utc(2026, 12, 24, 12, 0, 30),
                lasts=datetime.timedelta(days=400, microseconds=5),
            ),
            models.Moment.objects.create(name="Whole minute", at=utc(2026, 1, 1, 5)),
            models.Choice.objects.create(name="Choices", level=1, colour="b"),
        )
        if models.HAS_JSON:
            value = {"b": 1, "a": [1, 2.0, None], "é": "x\ny"}
            self.assert_unchanged(
                models.Json.objects.create(name="J", anything=value, always=value)
            )

    def test_relations(self):
        places, coded = make_places(), make_coded()
        ones = "plain by_code searched searched_by_code raw raw_by_code radio one"
        obj = models.Relation.objects.create(
            name="One", raw_coded=coded[0], **dict.fromkeys(ones.split(), places[2])
        )
        for name in [
            "many",
            "many_two_lists",
            "many_searched",
            "many_raw",
            "many_ticked",
        ]:
            getattr(obj, name).set(places)
        obj.many_coded.set(coded)
        self.assert_unchanged(obj, models.Relation.objects.create(name="Empty"))

    def test_own_and_hidden(self):
        own = models.Own.objects.create(
            name="One",
            price=1250,
            flags="a,c",
            amount="1.5 l",
            shout="LOUD",
            german_day=datetime.date(2026, 5, 6),
            moment=utc(2026, 1, 1, 1, 1, 1),
        )
        own.places.set(make_places())
        hidden = models.Hidden.objects.create(
            name="One", secret="s", data=b"\0", read_only=" a\nb ", left_out=" kept "
        )
        file = models.Attachment(name="File")
        file.file.save("ä b.txt", ContentFile(b"kept"))
        self.assert_unchanged(own, hidden, file)

    def make_parent(self):
        self.places = make_places()
        parent = models.Parent.objects.create(name="One")
        rows = {"parent": parent, "note": "a\nb"}
        for index in range(3):
            line = models.Line.objects.create(
                name=f"line {index}",
                amount=Decimal("1234.50"),
                day=datetime.date(2020, 1, 1),
                at=utc(2020, 1, 1, 1, 1, 1),
                place=self.places[index],
                **rows,
            )
            line.places.set(self.places)
            models.Ordered.objects.create(
                parent=parent, name=f"ordered {index}", position=index + 1
            )
            models.Paged.objects.create(name=f"paged {index}", **rows)
            models.Later.objects.create(name=f"later {index}", **rows)
            models.Keyed.objects.create(parent=parent, name=f"keyed {index}")
            models.Membership.objects.create(parent=parent, place=self.places[index])
        models.Only.objects.create(parent=parent, text="a\nb")
        return parent

    def test_rows(self):
        parent = self.make_parent()
        self.assert_unchanged(parent)
        # Opened this time, so the rows that load later are sent.
        self.page.get_by_role("heading", name="Laters").scroll_into_view_if_needed()
        self.expect(self.page.locator("[name=later-2-name]")).to_have_value("later 2")
        self.assertEqual(self.save_page(), {})

    @skipUnless(connection.vendor == "postgresql", "Set PGDATABASE.")
    def test_arrays(self):
        obj = models.Several.objects.create(
            name="One",
            words=["a, b", '["x"]', "é"],
            words_or_none=["one, two", "three\nfour", "a\r\nb\nc"],
            numbers=[1, -2],
            days=[datetime.date(2026, 1, 2)],
            chosen=["b", "a"],
            pairs=[[1, 2]],
            store={"a": "1", "b": None},
        )
        self.assert_unchanged(obj)
        page = self.page
        texts = page.locator("textarea[name=words_or_none]")
        texts.nth(0).fill("one, 2")
        box = page.locator(".br-array", has=page.locator("[name=words_or_none]"))
        box.get_by_role("button", name="Add another").click()
        page.keyboard.type("five")
        page.keyboard.press("Enter")
        page.keyboard.type("six")
        words = page.locator(".br-array", has=page.locator("[name=words]"))
        words.get_by_role("button", name="Remove").nth(1).click()
        self.assertEqual(
            self.save_page(),
            {
                self.key(obj, "words_or_none"): [
                    "one, 2",
                    "three\nfour",
                    "a\r\nb\nc",
                    "five\r\nsix",
                ],
                self.key(obj, "words"): ["a, b", "é"],
            },
        )

    # One change, and nothing else

    def test_change_of_something_else(self):
        mixed = models.Text.objects.create(name="One", long="a\nb\r\nc")
        moment = models.Moment.objects.create(
            name="One", day=datetime.date(900, 1, 1), at=utc(2026, 12, 24, 12, 0, 30)
        )
        places = make_places()
        relation = models.Relation.objects.create(
            name="One", plain=places[2], searched=places[2], raw=places[2]
        )
        for obj in (mixed, moment, relation):
            with self.subTest(obj=obj._meta.label):
                self.open(obj)
                self.page.locator("[name=name]").fill("Two")
                self.assertEqual(self.save_page(), {self.key(obj, "name"): "Two"})
                self.assertEqual(self.save_page(), {})
        box = self.page.get_by_role("combobox", name="Searched", exact=True)
        self.expect(box).to_have_value("Place 1234")

    def test_numbers_as_the_language_writes_them(self):
        for language, shown, typed in [
            ("de", "1.234,567", "7.654,321"),
            ("en", "1,234.567", "7,654.321"),
        ]:
            for model in (models.LocalNumber, models.BoxedNumber):
                changed = override_settings(
                    LANGUAGE_CODE=language, USE_THOUSAND_SEPARATOR=True
                )
                with self.subTest(language=language, model=model.__name__), changed:
                    self.check_numbers(model, language, shown, typed)

    def check_numbers(self, model, language, shown, typed):
        obj = model.objects.create(
            name="One",
            weight=Decimal("1234.567"),
            price=Decimal("1234.50"),
            whole=-1000,
        )
        with translation.override(language):
            button = translation.gettext("Save and continue editing")
        sent = []
        self.page.on(
            "request",
            lambda r: (
                sent.append(parse_qs(r.post_data)) if r.method == "POST" else None
            ),
        )
        self.open(obj)
        weight = self.page.locator("[name=weight]")
        self.expect(weight).to_have_value(shown)
        self.assertEqual(self.save_page(button), {})
        self.assertEqual(sent.pop()["weight"], [shown])
        self.page.locator("[name=name]").fill("Two")
        key = f"records.Number {obj.pk}"
        self.assertEqual(self.save_page(button), {f"{key} name": "Two"})
        self.assertEqual(sent.pop()["weight"], [shown])
        weight.fill(typed)
        self.assertEqual(self.save_page(button), {f"{key} weight": Decimal("7654.321")})
        self.assertEqual(sent.pop()["weight"], [typed])
        self.expect(weight).to_have_value(typed)

    def test_a_wrong_number_and_its_correction(self):
        """German and Dutch write 1.234,567 and English 1,234.567. The browser is English."""
        german = ("1,2,3", "-7.654,321", "-7654.321", "1.234,567")
        english = ("1,2.3,4", "-7,654.321", "-7654.321", "1,234.567")
        for language, texts in {"de": german, "nl": german, "en": english}.items():
            changed = override_settings(
                LANGUAGE_CODE=language, USE_THOUSAND_SEPARATOR=True
            )
            with self.subTest(language=language), changed:
                self.check_a_wrong_number(models.LocalNumber, language, *texts)

    def check_a_wrong_number(self, model, language, wrong, typed, stored, before):
        obj = model.objects.create(
            name="One", weight=Decimal("1234.567"), price=Decimal("0.10"), whole=5
        )
        with translation.override(language):
            button = translation.gettext("Save and continue editing")
        key = f"records.Number {obj.pk}"
        self.open(obj)
        weight = self.page.locator("[name=weight]")
        self.expect(weight).to_have_value(before)
        weight.fill(wrong)
        with self.lock:
            unchanged = tables()
        self.page.get_by_role("button", name=button, exact=True).click()
        self.expect(self.page.locator("#id_weight_error")).to_be_visible()
        with self.lock:
            self.assertEqual(differences(unchanged, tables()), {})
        # It still says what they typed, for them to correct.
        self.expect(weight).to_have_value(wrong)
        weight.fill(typed)
        self.page.locator("[name=price]").fill("0")
        self.page.locator("[name=whole]").fill("")
        found = self.save_page(button)
        changes = {"weight": Decimal(stored), "price": Decimal(0), "whole": None}
        self.assertEqual(found, {f"{key} {name}": v for name, v in changes.items()})
        self.page.reload()
        self.expect(weight).to_have_value(typed)
        self.expect(self.page.locator("[name=whole]")).to_have_value("")
        self.assertIn(self.page.locator("[name=price]").input_value(), ["0,00", "0.00"])
        self.assertEqual(self.save_page(button), {})

    def test_change_of_text(self):
        obj = models.Text.objects.create(
            name="One", long="a\nb", rich="<h2>One</h2><p>Two</p>"
        )
        self.open(obj)
        self.page.get_by_label("Long").press("ControlOrMeta+End")
        self.page.keyboard.press("Enter")
        self.page.keyboard.type("c")
        self.assertEqual(self.save_page(), {self.key(obj, "long"): "a\nb\nc"})

    def test_change_of_a_date(self):
        obj = models.Moment.objects.create(
            name="One", at=utc(2026, 12, 24, 12, 0, 30), day=datetime.date(900, 1, 1)
        )
        self.open(obj)
        self.page.locator("[name=at_0]").fill("2026-12-25")
        self.assertEqual(
            self.save_page(), {self.key(obj, "at"): utc(2026, 12, 25, 12, 0, 30)}
        )
        own = models.Own.objects.create(name="One")
        self.open(own)
        self.page.locator("[name=german_day]").fill("2026-05-07")
        self.assertEqual(
            self.save_page(), {self.key(own, "german_day"): datetime.date(2026, 5, 7)}
        )

    def test_change_of_relations(self):
        places = make_places()
        obj = models.Relation.objects.create(name="One", raw=places[0])
        obj.many_two_lists.set(places[:1])
        obj.many_searched.set(places[:1])
        self.open(obj)
        page = self.page
        page.get_by_role("combobox", name="Searched", exact=True).fill("1234")
        page.locator("li[role=option]", has_text="Place 1234").first.click()
        self.assertEqual(self.save_page(), {self.key(obj, "searched_id"): 1234})
        page.locator("[data-field=raw]").get_by_role("link", name="Look up").click()
        popup = page.frame_locator("dialog iframe")
        popup.get_by_role("link", name="Place 2", exact=True).click()
        self.expect(page.locator("[name=raw]")).to_have_value("2")
        self.assertEqual(self.save_page(), {self.key(obj, "raw_id"): 2})
        box = page.get_by_role("combobox", name="Many searched")
        box.click()  # Nobody types in a box they can't see. WebKit doesn't scroll to it.
        box.fill("Place 2")
        page.locator("li[role=option]", has_text="Place 2").first.click()
        self.assertEqual(list(self.save_page().values()), ["added"])
        with self.lock:
            self.assertEqual({p.pk for p in obj.many_searched.all()}, {1, 2})

    def test_only_the_main_button_adds_a_choice(self):
        places = make_places()
        obj = models.Relation.objects.create(name="One", raw=places[0])
        obj.many_searched.set(places[:1])
        self.open(obj)
        field = self.page.locator("[data-field=many_searched]")
        chips = field.locator(".br-chips li")
        self.expect(chips).to_have_count(1)
        field.get_by_role("combobox").click()  # As above.
        field.get_by_role("combobox").fill("Place 2")
        option = self.page.locator("li[role=option]", has_text="Place 2").first
        for button in ["right", "middle"]:
            with self.subTest(button=button):
                option.click(button=button)
                self.expect(option).to_be_visible()
                self.expect(chips).to_have_count(1)
        # Nothing is left of the clicks, also not in what's sent.
        field.get_by_role("combobox").press("Escape")
        self.assertEqual(self.save_page(), {})
        field.get_by_role("combobox").click()
        field.get_by_role("combobox").fill("Place 2")
        option.click()
        self.expect(chips).to_have_count(2)

    def test_conditional_fields(self):
        obj = models.Conditional.objects.create(
            name="One",
            only_b="kept",
            below_b="deep",
            only_special=utc(2026, 1, 1, 5, 5, 5),
            only_high=Decimal("5.50"),
        )
        obj.places.set(make_places())
        self.assert_unchanged(obj)
        self.expect(self.page.get_by_label("Only b")).to_be_hidden()
        self.page.get_by_label("Kind").select_option("b")
        self.expect(self.page.get_by_label("Only b")).to_have_value("kept")
        self.assertEqual(self.save_page(), {self.key(obj, "kind"): "b"})
        # Typed, and then hidden again.
        self.page.get_by_label("Only b").fill("typed")
        self.page.get_by_label("Kind").select_option("a")
        self.assertEqual(self.save_page(), {self.key(obj, "kind"): "a"})

    def test_change_of_rows(self):
        parent = self.make_parent()
        first, second, _third = parent.ordered.order_by("pk")
        self.open(parent)
        page = self.page
        page.locator("[name=lines-1-name]").fill("new")
        line = parent.lines.order_by("pk")[1]
        self.assertEqual(self.save_page(), {self.key(line, "name"): "new"})
        section = page.locator(".br-inline, fieldset, section").filter(
            has=page.locator("[name=ordered-0-name]")
        )
        section.last.locator(".br-handle").first.press("ArrowDown")
        self.assertEqual(
            self.save_page(),
            {self.key(first, "position"): 2, self.key(second, "position"): 1},
        )
        page.locator("[name=paged-0-DELETE]").check()
        gone = parent.paged.order_by("pk")[0]
        self.assertEqual(self.save_page(), {self.key(gone): "deleted"})

    def test_mistake_in_a_row(self):
        parent = self.make_parent()
        first, second, _third = parent.lines.order_by("pk")
        self.open(parent)
        page = self.page
        with self.lock:
            before = tables(self.ignored_tables)
        page.locator("[name=name]").fill("Two")
        page.locator("[name=lines-0-note]").fill("new")
        page.locator("[name=lines-1-name]").fill("")
        page.locator("[name=lines-3-name]").fill("added")
        page.get_by_role("button", name="Save and continue editing").click()
        self.expect(page.get_by_text("Nothing was saved yet")).to_be_visible()
        self.expect(page.get_by_text("This field is required.").first).to_be_visible()
        with self.lock:
            self.assertEqual(differences(before, tables(self.ignored_tables)), {})
        # The rest is still there, and is saved once.
        self.expect(page.locator("[name=name]")).to_have_value("Two")
        self.expect(page.locator("[name=lines-0-note]")).to_have_value("new")
        self.expect(page.locator("[name=lines-3-name]")).to_have_value("added")
        page.locator("[name=lines-1-name]").fill("right")
        found = self.save_page()
        with self.lock:
            added = parent.lines.get(name="added")
        self.assertEqual(
            found,
            {
                self.key(parent, "name"): "Two",
                self.key(first, "note"): "new",
                self.key(second, "name"): "right",
                self.key(added): "added",
            },
        )
        self.assertEqual(self.save_page(), {})

    def test_list(self):
        rows = [
            models.Listed.objects.create(
                name=f"row {index}",
                text="a\nb",
                amount=Decimal("1234.50"),
                at=utc(2026, 1, 1, 1, 1, 1),
                level=2,
                place=place,
            )
            for index, place in enumerate(make_places())
        ]
        self.open(rows[0], "changelist")
        self.page.locator("[name=form-1-amount]").fill("3")
        self.assertEqual(
            self.save_page("Save changes"), {self.key(rows[1], "amount"): 3}
        )
