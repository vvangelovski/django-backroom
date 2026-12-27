"""Fields and rows of other packages: saving without a change leaves them as they are."""

import datetime
from decimal import Decimal

import django
from django.contrib.auth.models import Group, Permission
from library.models import (
    Aisle,
    Area,
    Article,
    Book,
    Branch,
    Comment,
    Genre,
    Invoice,
    InvoiceLine,
    Leaflet,
    Opening,
    Parcel,
    Record,
    Shelf,
    Topic,
    Track,
    Zone,
)

from tests.round_trips import DIFFERENT, RoundTripMixin
from tests_packages.test_packages import PackageTestCase


class PackageRoundTrips(RoundTripMixin, PackageTestCase):
    forgives_microseconds = True
    # These keep each version on purpose.
    ignored_tables = [
        "library.HistoricalRecord",
        "reversion.Revision",
        "reversion.Version",
    ]
    named = {"price": Decimal("1234.50"), "published": datetime.date(2026, 1, 2)}

    def test_money(self):
        invoice = Invoice.objects.create(number="1", total=Decimal("1234.50"), paid=3)
        invoice.total_currency, invoice.paid_currency = "JPY", "USD"
        invoice.save()
        line = InvoiceLine.objects.create(invoice=invoice, price=1000)
        self.assert_untouched(invoice)
        self.assert_untouched(Invoice.objects.create(number="2", total=0))
        self.assert_saves(invoice, {"paid_0": "4.20"}, {"paid": Decimal("4.20")})
        self.assert_saves(
            invoice,
            {"invoiceline_set-0-price_1": "USD"},
            {f"library.InvoiceLine {line.pk} price_currency": "USD"},
        )

    def test_translated_text(self):
        leaflet = Leaflet.objects.create(
            title="One", title_de="Eins", title_he="אחת", text="a\nb", text_de="c\nd"
        )
        Leaflet.objects.filter(pk=leaflet.pk).update(text_he="")
        self.assert_untouched(leaflet, django=DIFFERENT)
        self.assert_saves(
            leaflet, {"title_de": "Zwei"}, {"title_de": "Zwei"}, django=DIFFERENT
        )

    def test_countries_phones_and_tags(self):
        branch = Branch.objects.create(
            name="Quay", country="NZ", ships_to=["NZ", "AU"], phone="+441212345678"
        )
        branch.tags.add("red", "two words", "a,b")
        branch.desk_set.create(label="1")
        branch.desk_set.create(label="2")
        self.assert_untouched(branch)
        self.assert_saves(branch, {"country": "MK"}, {"country": "MK"})
        self.assert_saves(branch, {"phone": ""}, {"phone": ""})
        parcel = Parcel.objects.create(name="Box", branch=branch)
        parcel.also_to.add(branch, Branch.objects.create(name="Loft"))
        parcel.tags.add("x y", "z")
        self.assert_untouched(parcel)
        self.assert_saves(parcel, {"name": "New"}, {"name": "New"})

    def test_rows_with_an_order_and_a_history(self):
        record = Record.objects.create(name="One", **self.named)
        for place, title in enumerate("abc"):
            Track.objects.create(record=record, title=title, place=place)
        self.assert_untouched(record)
        article = Article.objects.create(name="One", **self.named)
        Comment.objects.create(article=article, text="Yes")
        self.assert_untouched(article)
        self.assert_untouched(Book.objects.create(name="One", **self.named))
        self.assert_untouched(Opening.get_solo())

    def test_trees(self):
        """A node keeps its place among the others, also with four levels."""
        for model in (Shelf, Aisle):
            top = model.objects.create(name="m")
            below = model.objects.create(name="b", parent=top)
            model.objects.create(name="a", parent=top)
            model.objects.create(name="deep", parent=below)
            model.objects.create(name="c")
        for model in (Topic, Genre, Zone, Area):
            top = model.add_root(name="m")
            for name in "bcd":
                model.objects.get(pk=top.pk).add_child(name=name)
            model.objects.get(name="b").add_child(name="deep")
            model.add_root(name="z")
        for model in (Shelf, Aisle, Topic, Genre, Zone, Area):
            for node in model.objects.all():
                with self.subTest(model=model.__name__, node=node.name):
                    ours = self.outcome(self.backroom, node)
                    self.assertEqual(ours, self.outcome(self.django, node))
                    if django.VERSION >= (5, 2):
                        self.assertEqual(ours, {})
                    else:
                        # Older versions of the package number the nodes anew each time.
                        names = {key.split(" ")[-1] for key in ours}
                        self.assertLessEqual(names, {"path", "sib_order"})

    def test_people(self):
        group = Group.objects.create(name="Staff")
        group.permissions.set(Permission.objects.all()[:5])
        self.user.groups.add(group)
        self.user.user_permissions.set(Permission.objects.all()[3:9])
        self.assert_untouched(group)
        # The password isn't in the form, and stays.
        self.assert_untouched(self.user)
