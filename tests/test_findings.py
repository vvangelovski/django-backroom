"""Smaller things that came up while trying the admin out."""

import copy
import datetime
import gc
import html
import json
import re
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from types import MethodType, SimpleNamespace
from typing import Generic, TypeVar
from unittest import mock

from desk.models import PackedLine
from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.admin.widgets import (
    FilteredSelectMultiple,
    ForeignKeyRawIdWidget,
)
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.middleware import SessionMiddleware
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.paginator import Page
from django.db import connection, models
from django.db.models.fields.related_descriptors import ForwardManyToOneDescriptor
from django.http import HttpResponse, QueryDict
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html
from shop.admin import (
    OrderAdmin,
    OrderLineInline,
    ProductAdmin,
    ShipperAdmin,
    SupplierAdmin,
)
from shop.models import Category, Customer, Order, OrderLine, Product, Shipper, Supplier

from backroom import changes, checks, compat, conflicts, copies, live, packages, turbo
from backroom.actions import is_allowed
from backroom.checks import check_model_admins, check_settings
from backroom.dashboard import Chart
from backroom.display import display_found, display_value
from backroom.filters import TextFilter
from backroom.replacing import replace_widgets
from backroom.trees import Tree

from . import logged
from .test_forms import PIXEL, patch_admin
from .test_overrides import Urls
from .test_views import AdminTestCase


class SaveTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Bistro Lumen")
        self.order = Order.objects.create(customer=customer)
        self.url = f"/admin/shop/order/{self.order.pk}/change/"

    def add_lines(self, count):
        for number in range(count):
            product = Product.objects.create(
                name=f"Jar {number}", category=self.category, unit_price=1
            )
            self.order.lines.create(
                product=product, unit_price=number + 1, quantity=1, position=number
            )

    def data(self, lines=(), **changes):
        data = {
            "customer": self.order.customer_id,
            "status": "open",
            "ordered": self.order.ordered,
            "initial-ordered": self.order.ordered,
            "lines-TOTAL_FORMS": len(lines),
            "lines-INITIAL_FORMS": len(lines),
        }
        for number, line in enumerate(lines):
            for name in [
                "id",
                "order_id",
                "product_id",
                "unit_price",
                "quantity",
                "position",
            ]:
                key = f"lines-{number}-{name.replace('_id', '')}"
                data[key] = getattr(line, name)
        return {**data, **changes}

    def test_history_leaves_out_what_the_model_undid(self):
        self.add_lines(1)
        patch_admin(self, OrderAdmin, conditional_fields={})
        later = "2036-12-20"
        data = self.data(self.order.lines.all(), shipped=later, required=later)
        self.assertRedirects(self.client.post(self.url, data), "/admin/shop/order/")
        self.order.refresh_from_db()
        self.assertIsNone(self.order.shipped)
        [entry] = json.loads(LogEntry.objects.latest("pk").change_message)
        self.assertEqual(entry["changed"]["fields"], [logged("Required")])

    def test_copy_has_the_rows_of_every_page(self):
        self.add_lines(5)
        patch_admin(self, OrderLineInline, per_page=2)
        patch_admin(self, OrderAdmin, save_as=True)
        url = f"{self.url}?lines-page=2"
        data = self.data(self.order.lines.all()[2:4], _saveasnew="1")
        data["lines-0-unit_price"] = "99"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        copy = Order.objects.exclude(pk=self.order.pk).get()
        prices = sorted(copy.lines.values_list("unit_price", flat=True))
        self.assertEqual(prices, [Decimal(n) for n in (1, 2, 4, 5, 99)])
        self.assertEqual(self.order.lines.count(), 5)

    def test_redirect_for_a_script(self):
        self.add_lines(1)
        data = self.data(self.order.lines.all(), required="2036-12-20")
        headers = {"X-Backroom-Form": "1"}
        response = self.client.post(self.url, data, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Backroom-Location"], "/admin/shop/order/")
        page = self.client.get("/admin/shop/order/")
        self.assertContains(page, "changed successfully")


class UpgradeTests(AdminTestCase):
    def test_message_waits_for_the_page_with_the_new_files(self):
        version = self.client.get("/admin/").context["backroom_version"]
        self.client.post(
            f"/admin/shop/product/{self.product.pk}/change/",
            self.product_data(name="New"),
        )
        url = "/admin/shop/product/"
        turbo = {"X-Turbo-Request-Id": "1"}
        for theirs in ["older", version]:
            with self.subTest(theirs):
                headers = {**turbo, "X-Backroom-Version": theirs}
                page = self.client.get(url, headers=headers)
                self.assertContains(page, "changed successfully")
        self.assertNotContains(self.client.get(url), "changed successfully")

    def test_address_of_logging_out(self):
        self.assertEqual(self.client.get("/admin/logout/").status_code, 405)
        self.client.logout()
        self.assertRedirects(
            self.client.get("/admin/logout/"), "/admin/", target_status_code=302
        )


class LogTests(AdminTestCase):
    url = "/admin/admin/logentry/"

    def setUp(self):
        super().setUp()
        self.client.post(
            f"/admin/shop/product/{self.product.pk}/delete/", {"post": "yes"}
        )

    def test_who_deleted_something(self):
        self.assertContains(self.client.get("/admin/"), f'href="{self.url}"')
        page = self.client.get(self.url)
        self.assertContains(page, str(self.product))
        self.assertContains(page, "Deletion")
        entry = LogEntry.objects.get()
        page = self.client.get(f"{self.url}{entry.pk}/change/")
        self.assertContains(page, str(self.product))
        self.assertNotContains(page, 'name="_save"')
        self.assertEqual(self.client.get(f"{self.url}add/").status_code, 403)

    def test_needs_the_permission(self):
        self.login_with("view_product")
        self.assertNotContains(self.client.get("/admin/"), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        permission = ContentType.objects.get_for_model(LogEntry).permission_set.get(
            codename="view_logentry"
        )
        self.client.get("/admin/").wsgi_request.user.user_permissions.add(permission)
        self.assertEqual(self.client.get(self.url).status_code, 200)


class LookupTests(AdminTestCase):
    def test_text_filter_reads_text_and_not_its_markup(self):
        patch_admin(self, ProductAdmin, list_filter=[("description", TextFilter)])
        Product.objects.update(description="<div>Salt &amp; <em>pepper</em></div>")
        for term, count in [
            ("salt & ", 1),
            ("pepper", 1),
            ("div", 0),
            ("em>", 0),
            ("(", 0),
        ]:
            page = self.client.get(
                "/admin/shop/product/", {"description__icontains": term}
            )
            with self.subTest(term):
                self.assertEqual(page.context["list"].changelist.result_count, count)

    def test_exact_name_comes_first(self):
        for name in [*(f"A{n:02} olives" for n in range(30)), "Olives"]:
            Product.objects.create(name=name, category=self.category, unit_price=1)
        query = {
            "app_label": "shop",
            "model_name": "orderline",
            "field_name": "product",
        }
        url = "/admin/autocomplete/"
        answer = self.client.get(url, {**query, "term": "olives"}).json()
        self.assertEqual(answer["results"][0]["text"], "Olives")
        self.assertEqual(answer["results"][1]["text"], "A00 olives")
        self.assertTrue(answer["pagination"]["more"])

    def test_few_matches_are_found_before_sorting(self):
        # In order, a database may read all of a big table to fill a page of them.
        for name in ["Rye rolls", "Rye loaf"]:
            Product.objects.create(name=name, category=self.category, unit_price=1)
        query = {
            "app_label": "shop",
            "model_name": "orderline",
            "field_name": "product",
        }
        for term, names in [("rye", ["Rye loaf", "Rye rolls"]), ("nothing", [])]:
            with CaptureQueriesContext(connection) as asked:
                answer = self.client.get(
                    "/admin/autocomplete/", {**query, "term": term}
                ).json()
            self.assertEqual([one["text"] for one in answer["results"]], names)
            self.assertFalse(answer["pagination"]["more"])
            products = [q["sql"] for q in asked if 'FROM "shop_product"' in q["sql"]]
            self.assertNotIn("ORDER BY", products[0])
            self.assertEqual(len(products), 1 + bool(names))

    def test_exactly_a_page_of_matches(self):
        for number in range(20):
            Supplier.objects.create(name=f"Rye {number:02}")
        url = "/admin/autocomplete/?app_label=shop&model_name=product&field_name=supplier&term=rye"
        for more in [False, True]:
            answer = self.client.get(url).json()
            self.assertEqual(len(answer["results"]), 20)
            self.assertEqual(answer["pagination"]["more"], more)
            Supplier.objects.create(name="Rye 20")


class ChartTests(SimpleTestCase):
    def test_no_series(self):
        Chart("Sales", labels=["May"], series={})


class SkillTests(AdminTestCase):
    """From moving projects with only the coding agent skill to go by."""

    def test_time_zone_reaches_both_boxes(self):
        # New York's offset in winter is five hours, the server's may be anything.
        with self.settings(TIME_ZONE="America/New_York"), timezone.override(None):
            page = self.client.get("/admin/shop/product/add/")
        date, time = re.findall(
            r'data-br-now-offset-value="(-?\d+)"[^>]*><input[^>]*offer_ends_', page.text
        )
        self.assertEqual(date, time)
        self.assertIn(int(date), (-5 * 3600, -4 * 3600))

    def test_now_is_the_servers_without_time_zones_too(self):
        with self.settings(USE_TZ=False, TIME_ZONE="Asia/Tokyo"):
            page = self.client.get("/admin/shop/product/add/")
        self.assertIn('data-br-now-offset-value="32400"', page.text)
        self.assertIn(">Asia/Tokyo</span>", page.text)

    def test_filter_that_picks_a_choice_by_itself(self):
        class Stock(admin.SimpleListFilter):
            title, parameter_name = "stock", "stock"

            def lookups(self, request, model_admin):
                return [("gone", "Gone"), ("all", "Any")]

            def queryset(self, request, queryset):
                return queryset

            def choices(self, changelist):
                yield {"selected": self.value() is None, "display": "On sale"}
                yield {"selected": self.value() == "gone", "display": "Gone"}

        class Plain(admin.SimpleListFilter):
            title, parameter_name = "plain", "plain"
            lookups = Stock.lookups
            queryset = Stock.queryset

        patch_admin(self, ProductAdmin, list_filter=[Stock, Plain])
        view = self.client.get("/admin/shop/product/").context_data["list"].filters
        self.assertEqual([one.summary for one in view], ["On sale", ""])

    def test_text_in_a_box_for_numbers(self):
        class CodeForm(forms.ModelForm):
            class Meta:
                model = Supplier
                fields = ["name"]
                widgets = {"name": forms.NumberInput}

        patch_admin(self, SupplierAdmin, form=CodeForm, fieldsets=None)
        page = self.client.get("/admin/shop/supplier/add/")
        self.assertContains(page, 'name="name"')

    def test_raw_id_with_a_label_of_its_own(self):
        class Mine(ForeignKeyRawIdWidget):
            def label_and_url_for_value(self, value):
                return f"Number {value}", "/mine/"

        rel = Product._meta.get_field("category").remote_field
        form = forms.Form()
        form.fields["category"] = forms.CharField(widget=Mine(rel, admin.site))
        replace_widgets(form)
        widget = form.fields["category"].widget
        self.assertIn("Number 7", widget.render("category", 7))
        self.assertNotIn("/mine/", widget.render("category", 7))
        widget.links_names = True
        self.assertInHTML('<a href="/mine/">Number 7</a>', widget.render("category", 7))

    def test_exact_match_comes_first(self):
        for name in ["Tea house", "House of tea", "Tea"]:
            Supplier.objects.create(name=name)
        Customer.objects.create(company="Tea and more")
        answer = self.client.get("/admin/search/?term=tea").json()["results"]
        self.assertEqual(answer[0]["text"], "Tea")

    def test_way_to_a_new_password(self):
        self.client.logout()
        self.assertNotContains(self.client.get("/admin/login/"), "Forgotten")
        urls = import_module("config.urls").urlpatterns
        reset = path("reset/", lambda request: None, name="admin_password_reset")
        with self.settings(ROOT_URLCONF=Urls(reset, *urls)):
            page = self.client.get("/admin/login/")
        self.assertContains(page, '<a href="/reset/"')

    def test_missing_value_of_a_field_that_cannot_write_it(self):
        class ArrayField(models.CharField):
            def value_to_string(self, obj):
                return ",".join(self.value_from_object(obj))

        field = ArrayField(name="codes")
        field.set_attributes_from_name("codes")
        obj = SimpleNamespace(
            codes=None, _meta=SimpleNamespace(many_to_many=[], concrete_fields=[field])
        )
        self.assertEqual(conflicts.stored(obj, {"codes"}), {"codes": ""})
        obj.codes = ["a"]
        self.assertEqual(conflicts.stored(obj, {"codes"}), {"codes": "a"})

    def test_page_that_a_package_builds_itself(self):
        class Nested(admin.ModelAdmin):
            def change_view(self, request, object_id):
                return self.render_change_form(request, {})

        class Calls(admin.ModelAdmin):
            def change_view(self, request, object_id):
                response = super().change_view(request, object_id)
                return response or self.render_change_form(request, {})

        for cls, names in [(Nested, ["change_view()"]), (Calls, [])]:
            found = compat.django_page_reasons(cls(Product, admin.site), "form")
            self.assertEqual(found, names)


class LastRoundTests(AdminTestCase):
    """From trying out the example shop and moving projects over."""

    def form_data(self, page):
        """What a browser would send back for a page nobody touched."""
        form = page.context["form"]
        opened = re.search(r'name="_opened" value="([^"]*)"', page.text)[1]
        data = {"_opened": html.unescape(opened)}
        for bound in form:
            value = bound.value()
            widget = bound.field.widget
            if isinstance(value, (list, tuple)):
                data[bound.html_name] = value
            elif hasattr(widget, "widgets"):
                parts = widget.decompress(value)
                for name, part, inner in zip(
                    [f"_{index}" for index in range(len(parts))], parts, widget.widgets
                ):
                    data[bound.html_name + name] = inner.format_value(part) or ""
            elif value not in (None, False) and not hasattr(value, "storage"):
                data[bound.html_name] = value
        return data

    def test_untouched_values_that_a_form_sends_differently(self):
        moment = timezone.now().replace(microsecond=123456)
        User.objects.create_user("ann", email="ann@example.com", last_login=moment)
        user = User.objects.get(username="ann")
        url = f"/admin/auth/user/{user.pk}/change/"
        data = self.form_data(self.client.get(url))
        later = moment.replace(microsecond=5) + datetime.timedelta(minutes=3)
        User.objects.filter(pk=user.pk).update(last_login=later)
        response = self.client.post(url, {**data, "first_name": "Ann"})
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual((user.first_name, user.last_login), ("Ann", later))

    def test_text_that_a_form_sends_differently(self):
        text = models.TextField(name="notes")
        text.set_attributes_from_name("notes")
        meta = SimpleNamespace(many_to_many=[], concrete_fields=[text])
        found = {
            conflicts.stored(SimpleNamespace(notes=value, _meta=meta), {"notes"})[
                "notes"
            ]
            for value in ["a\nb", "a\r\nb", " a\nb\n"]
        }
        self.assertEqual(found, {"a\nb"})

    def test_both_entered_the_same(self):
        url = f"/admin/shop/product/{self.product.pk}/change/"
        data = self.form_data(self.client.get(url))
        Product.objects.update(units_in_stock=84)
        response = self.client.post(url, {**data, "units_in_stock": 84}, follow=True)
        self.assertContains(response, "Units in stock: 84")

    def test_file_that_was_lost_twice(self):
        picture = SimpleUploadedFile("pears.png", PIXEL, "image/png")
        data = {"name": "", "image": picture}
        page = self.client.post("/admin/shop/product/add/", data)
        lost = re.search(r'name="(image-_lost)" value="([^"]*)"', page.text)
        page = self.client.post("/admin/shop/product/add/", {lost[1]: lost[2]})
        self.assertContains(page, "Choose “pears.png” again", status_code=422)

    def test_blank_rows_after_a_row_is_gone(self):
        data = QueryDict(mutable=True)
        data.update({"r-TOTAL_FORMS": "3", "r-INITIAL_FORMS": "2", "r-0-id": "1"})
        data.update({"r-1-id": "2", "r-2-day": "x", "initial-r-2-day": "x"})
        kept = conflicts.without_rows(data, "r", [0])
        self.assertEqual(kept["initial-r-1-day"], "x")
        self.assertEqual(kept["r-0-id"], "2")
        self.assertNotIn("r-2-day", kept)

    def test_keys_of_the_rows_on_the_page(self):
        data = {"r-INITIAL_FORMS": "3", "r-0-id": "4", "r-2-id": "6"}
        self.assertEqual(copies.shown_keys(data, "r", Product), "4,6")
        self.assertEqual(copies.shown_keys({"r-_shown": "1,2"}, "r", Product), "1,2")

    def test_every_script_of_a_page_counts_as_its_version(self):
        base = (
            Path(turbo.__file__).parent / "templates/backroom/base.html"
        ).read_text()
        files = set(
            re.findall(r"'backroom/([^']+\.(?:js|css))'[^>]*data-turbo-track", base)
        )
        self.assertGreater(len(files), 10)
        self.assertEqual(files, set(turbo.FILES))

    def test_new_rows_from_someone_who_may_not_change_them(self):
        """What orders the rows is only left out where nobody can add one."""
        user = self.client.get("/admin/").wsgi_request.user
        user.is_superuser = False
        user.save()
        codes = ["change_order", "view_orderline", "add_orderline"]
        user.user_permissions.set(Permission.objects.filter(codename__in=codes))
        order = Order.objects.filter(lines__isnull=False).first()
        if order is None:
            order = Order.objects.create(
                customer=Customer.objects.create(company="Bar")
            )
        address = f"/admin/shop/order/{order.pk}/change/"
        self.assertContains(self.client.get(address), "lines-__prefix__-position")
        user.user_permissions.remove(Permission.objects.get(codename="add_orderline"))
        self.assertNotContains(self.client.get(address), "Position")

    def test_refused_form_after_an_upgrade(self):
        url = "/admin/shop/product/add/"
        old = self.client.post(url, {}, headers={"X-Backroom-Version": "old"})
        self.assertIn("X-Backroom-Outdated", old.headers)
        for look in ({"ACCENT": "#123456"}, {"SIDEBAR_COLOR": "accent"}):
            with self.settings(BACKROOM={**settings.BACKROOM, **look}):
                changed = turbo.version()
            self.assertNotEqual(changed, turbo.version())
        new = self.client.post(url, {}, headers={"X-Backroom-Version": turbo.version()})
        self.assertNotIn("X-Backroom-Outdated", new.headers)

    def test_list_edits_after_a_row_was_deleted(self):
        first, gone = [Shipper.objects.create(name=n, phone="1") for n in "AB"]
        data = {"form-TOTAL_FORMS": 2, "form-INITIAL_FORMS": 2, "_save": 1}
        for index, row in enumerate([gone, first]):
            data.update({f"form-{index}-id": row.pk, f"form-{index}-phone": "2"})
        page = self.client.get("/admin/shop/shipper/")
        # What the page knew about each row has the row's old number.
        pattern = r'name="form-(\d+)-(id|_opened)" value="([^"]*)"'
        sent = {(n, name): v for n, name, v in re.findall(pattern, page.text)}
        for index, row in enumerate([gone, first]):
            (number,) = [n for (n, _name), v in sent.items() if v == str(row.pk)]
            opened = html.unescape(sent[number, "_opened"])
            data[f"form-{index}-_opened"] = opened
        gone.delete()
        page = self.client.post("/admin/shop/shipper/", data, follow=True)
        self.assertContains(page, "Shipper 1: deleted, so what you typed there")
        first.refresh_from_db()
        self.assertEqual(first.phone, "2")

    def test_staff_cannot_make_themselves_superusers(self):
        clerk = User.objects.create_user("clerk", password="pw", is_staff=True)
        wanted = Permission.objects.filter(codename__in=["view_user", "change_user"])
        clerk.user_permissions.set(wanted)
        self.client.force_login(clerk)
        url = f"/admin/auth/user/{clerk.pk}/change/"
        data = self.form_data(self.client.get(url))
        self.client.post(url, {**data, "is_superuser": "on"})
        clerk.refresh_from_db()
        self.assertFalse(clerk.is_superuser)
        owner = User.objects.filter(is_superuser=True).first()
        response = self.client.post(f"/admin/auth/user/{owner.pk}/change/", data)
        self.assertEqual(response.status_code, 403)


class PackageFieldTests(SimpleTestCase):
    """What fields of django-countries and django-taggit showed."""

    def test_several_choices_in_the_history(self):
        field = forms.MultipleChoiceField(choices=[("de", "Germany"), ("fr", "France")])
        self.assertEqual(changes.as_text(field, ["fr", "de"]), "France, Germany")

    def test_a_field_that_is_like_many_to_many(self):
        field = mock.Mock(many_to_many=True, spec=["many_to_many"])
        value = mock.Mock(**{"all.return_value": ["red", "blue"]})
        model_admin = mock.Mock(**{"get_empty_value_display.return_value": "-"})
        shown = display_found("tags", None, model_admin, False, field, None, value)
        self.assertEqual(shown.content, "red, blue")


class ButtonPermissionTests(TestCase):
    def test_a_permission_without_a_method_of_its_own(self):
        request = mock.Mock(user=User.objects.create_user("ann"))
        function = mock.Mock(allowed_permissions=["refund"])
        model_admin = OrderAdmin(Order, admin.site)
        with mock.patch.object(OrderAdmin, "has_refund_permission", None):
            self.assertFalse(is_allowed(model_admin, request, function, None))
            order = ContentType.objects.get_for_model(Order)
            permission, _ = Permission.objects.get_or_create(
                codename="refund_order", content_type=order
            )
            request.user.user_permissions.add(permission)
            request.user = User.objects.get(username="ann")
            self.assertTrue(is_allowed(model_admin, request, function, None))


def sidebar_for(request):
    link = {"label": "Reports", "url": "/reports/"}
    return [{"title": f"For {request.user.username}", "items": [link]}]


class MapProjectTests(AdminTestCase):
    """From trying it in projects with many maps."""

    # No photos.
    supplier_data = {
        "name": "Acme",
        "photos-TOTAL_FORMS": 0,
        "photos-INITIAL_FORMS": 0,
    }

    def test_values_kept_out_of_the_history(self):
        supplier = Supplier.objects.create(name="Acme", country="Spain")
        url = f"/admin/shop/supplier/{supplier.pk}/"
        for names in ((), ("country",)):
            patch_admin(self, SupplierAdmin, unrecorded_fields=names)
            country = "France" if names else "Italy"
            self.client.post(
                url + "change/", {**self.supplier_data, "country": country}
            )
            supplier.refresh_from_db()
            self.assertEqual(supplier.country, country)
            message = LogEntry.objects.latest("pk").change_message
            self.assertIn("ountry", message)
            self.assertEqual("Italy" in message, not names)
        # Not even what was stored before.
        self.assertNotContains(self.client.get(url + "history/"), "Italy")

    def test_no_values_in_the_history_at_all(self):
        supplier = Supplier.objects.create(name="Acme", country="Spain")
        url = f"/admin/shop/supplier/{supplier.pk}/"
        self.client.post(url + "change/", {**self.supplier_data, "country": "Italy"})
        self.assertContains(self.client.get(url + "history/"), "Italy")
        with override_settings(BACKROOM={"HISTORY_VALUES": False}):
            page = self.client.get(url + "history/")
            self.assertContains(page, "ountry.")
            self.assertNotContains(page, "Italy")
            self.client.post(
                url + "change/", {**self.supplier_data, "country": "France"}
            )
        message = LogEntry.objects.latest("pk").change_message
        self.assertIn("ountry", message)
        self.assertNotIn("France", message)

    @override_settings(BACKROOM={})
    def test_values_only_if_asked_for(self):
        supplier = Supplier.objects.create(name="Acme", country="Spain")
        url = f"/admin/shop/supplier/{supplier.pk}/change/"
        self.client.post(url, {**self.supplier_data, "country": "Italy"})
        message = LogEntry.objects.latest("pk").change_message
        self.assertIn("ountry", message)
        self.assertNotIn("Italy", message)
        self.assertNotIn(changes.KEY, message)

    def test_taking_out_stored_values_as_in_the_guide(self):
        supplier = Supplier.objects.create(name="Acme", country="Spain")
        url = f"/admin/shop/supplier/{supplier.pk}/"
        self.client.post(url + "change/", {**self.supplier_data, "country": "Italy"})
        entry = LogEntry.objects.latest("pk")
        self.assertIn("Italy", entry.change_message)
        said = entry.get_change_message()
        LogEntry.objects.create(
            user=entry.user, action_flag=2, change_message='My "values" changed.'
        )
        guide = Path(__file__).parents[1].joinpath("docs/guides/access.md").read_text()
        code = re.search(r"```python\n(import json\n.*?)```", guide, re.S)[1]
        exec(code, {})
        entry = LogEntry.objects.get(pk=entry.pk)
        self.assertNotIn("Italy", entry.change_message)
        self.assertEqual(entry.get_change_message(), said)
        page = self.client.get(url + "history/")
        self.assertContains(page, "ountry.")

    def test_secrets_inside_json(self):
        for value, shown in [
            ({"user": "anna", "password": "pw"}, '{"user": "anna", "password": "…"}'),
            ('[{"api_key": "k", "n": 1}]', '[{"api_key": "…", "n": 1}]'),
            ('{"token": ""}', '{"token": ""}'),
            ("{not json", "{not json"),
            ("password", "password"),
        ]:
            self.assertEqual(changes.without_secrets(value), shown)

    def test_fields_that_are_not_stored_as_typed(self):
        class EncryptedCharField(models.CharField):
            pass

        supplier = Supplier(name="Acme")
        self.assertTrue(changes.is_stored_openly(supplier, "name"))
        self.assertFalse(changes.is_stored_openly(supplier, "only_in_the_form"))
        with mock.patch.object(
            type(supplier)._meta, "get_field", return_value=EncryptedCharField()
        ):
            self.assertFalse(changes.is_stored_openly(supplier, "name"))

    def test_a_link_below_the_address_of_another(self):
        items = ["shop.Order", {"label": "Map", "url": "/admin/shop/order/add/"}]
        sections = [{"title": "Sales", "items": items}]
        with override_settings(BACKROOM={"SIDEBAR": sections}):
            page = self.client.get("/admin/shop/order/add/")
        current = [
            item["label"]
            for item in page.context["sidebar"][0]["items"]
            if item["is_current"]
        ]
        self.assertEqual(current, ["Map"])

    def test_a_sidebar_from_a_function(self):
        with override_settings(BACKROOM={"SIDEBAR": f"{__name__}.sidebar_for"}):
            self.assertEqual(check_settings(None), [])
            page = self.client.get("/admin/")
        self.assertContains(page, "For root")
        self.assertContains(page, "/reports/")

    def test_classes_of_a_fieldset(self):
        with mock.patch.object(
            SupplierAdmin,
            "fieldsets",
            [(None, {"fields": ["name", "country"], "classes": ["wide", "mine"]})],
        ):
            page = self.client.get("/admin/shop/supplier/add/")
        self.assertRegex(page.content.decode(), r'class="[^"]*\bmine\b')

    def test_the_id_of_an_inline(self):
        page = self.client.get("/admin/shop/order/add/")
        self.assertContains(page, 'id="lines-group"')

    def test_boxes_that_need_the_jquery_of_the_admin(self):
        class Box(forms.TextInput):
            class Media:
                js = ["admin/js/jquery.init.js", "box.js"]

        class BoxForm(forms.ModelForm):
            class Meta:
                model = Supplier
                fields = ["name"]
                widgets = {"name": Box}

        patch_admin(self, SupplierAdmin, form=BoxForm)
        found = [p for p in check_model_admins(None) if p.id == "backroom.W008"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("name", found[0].msg)

    def test_models_without_a_class_of_their_own_are_all_looked_at(self):
        def problems(model_admin):
            return ["name"] if model_admin.model is Supplier else []

        site = admin.AdminSite()
        site.register([Category, Supplier])
        with mock.patch.multiple(
            checks, registered_sites=lambda: [site], boxes_without_jquery=problems
        ):
            (found,) = check_model_admins(None)
        self.assertEqual((found.id, found.obj), ("backroom.W008", Supplier))

    def test_scripts_that_need_the_jquery_of_the_admin(self):
        def found(*scripts):
            media = type("Media", (), {"js": scripts})
            cls = type("ScriptAdmin", (SupplierAdmin,), {"Media": media})
            model_admin = cls(Supplier, admin.site)
            return [
                path for path, _source in checks.scripts_without_jquery(model_admin)
            ]

        read = checks.script_text
        texts = {
            "needs.js": "(function($) { $('a') })(django.jQuery);",
            "brings.js": "window.django = { jQuery: window.jQuery.noConflict(true) };",
            "plain.js": "document.querySelector('a');",
        }
        # Django's own files as they are: one of them brings jQuery, but not to our pages.
        with mock.patch.object(
            checks, "script_text", lambda path: texts.get(path) or read(path)
        ):
            self.assertEqual(found("plain.js", "needs.js"), ["needs.js"])
            self.assertEqual(found("brings.js", "needs.js"), [])
            with mock.patch.object(
                SupplierAdmin, "django_pages", ["form"], create=True
            ):
                self.assertEqual(found("needs.js"), [])
        self.assertIn("jQuery", checks.script_text("admin/js/jquery.init.js"))

    def test_the_other_side_of_a_one_to_one_in_a_list(self):
        customer = Customer.objects.create(company="Corner")
        PackedLine.objects.create(
            line=Order.objects.create(customer=customer).lines.create(
                product=self.product, unit_price=1
            )
        )
        Order.objects.create(customer=customer).lines.create(
            product=self.product, unit_price=1
        )
        lines = admin.ModelAdmin(OrderLine, admin.site)
        shown = [
            str(display_value("packed", line, lines).content)
            for line in OrderLine.objects.order_by("pk")
        ]
        self.assertEqual(shown, [str(PackedLine.objects.get()), "-"])

    def test_text_of_scripts_from_elsewhere(self):
        self.assertEqual(checks.script_text("https://example.com/x.js"), "")

    def test_a_rule_that_fails_in_the_menu(self):
        supplier = Supplier.objects.create(name="Acme")

        def has_add_permission(self, request, obj=None):
            raise AttributeError("owner")

        def refuse(self, request, obj=None):
            return False

        with mock.patch.multiple(
            SupplierAdmin,
            has_add_permission=has_add_permission,
            has_view_permission=refuse,
            has_change_permission=refuse,
            create=True,
        ), self.assertLogs("backroom", "ERROR"):
            page = self.client.get(f"/admin/shop/supplier/{supplier.pk}/change/")
        self.assertContains(page, "You don’t have permission", status_code=403)

    def test_a_project_that_forbids_deleting_more(self):
        """What only its own ``get_deleted_objects()`` knows of stops it as well."""
        supplier = Supplier.objects.create(name="Acme")

        def get_deleted_objects(self, objs, request):
            found = admin.ModelAdmin.get_deleted_objects(self, objs, request)
            return (*found[:3], ["Contract: 2026"])

        with mock.patch.object(
            SupplierAdmin, "get_deleted_objects", get_deleted_objects, create=True
        ):
            address = f"/admin/shop/supplier/{supplier.pk}/delete/"
            self.assertContains(self.client.get(address), "Contract: 2026")
            answer = self.client.post(address, {"post": "yes"})
            self.assertContains(answer, "Contract: 2026", status_code=422)
            data = {"action": "delete_selected", "_selected_action": supplier.pk}
            for more in ({}, {"post": "yes"}):
                answer = self.client.post("/admin/shop/supplier/", {**data, **more})
                self.assertContains(answer, "Contract: 2026")
        self.assertTrue(Supplier.objects.filter(pk=supplier.pk).exists())

    def test_middleware_that_reads_the_session(self):
        session = SessionStore()
        session["name"] = "Anna"
        unsaved = live.UnsavedSession(session)
        self.assertTrue(unsaved.accessed)
        self.assertFalse(unsaved.is_empty())
        self.assertEqual(unsaved.get("name"), "Anna")
        # What makes Django's own middleware save nothing.
        unsaved.modified = True
        request = SimpleNamespace(session=unsaved, COOKIES={})
        response = HttpResponse()
        middleware = SessionMiddleware(lambda request: response)
        with mock.patch.object(SessionStore, "save") as save:
            self.assertIs(middleware.process_response(request, response), response)
        save.assert_not_called()

    def test_methods_that_a_class_adds_to_itself(self):
        class HandleAdmin(admin.ModelAdmin):
            is_on = False

            def __init__(self, *args):
                super().__init__(*args)
                self.handle = MethodType(lambda this, obj=None: this.is_on, self)

        original = HandleAdmin(Supplier, admin.site)
        clone = copy.copy(original)
        compat.bind_methods(clone, original)
        clone.is_on = True
        self.assertTrue(clone.handle())
        self.assertFalse(original.handle())

    def test_a_class_whose_first_base_is_generic(self):
        class Rows(Generic[TypeVar("Row")]):
            pass

        class RowsAdmin(Rows, admin.ModelAdmin):
            pass

        class PackagePages:
            pass

        site = admin.AdminSite()
        site.register(Supplier, RowsAdmin)
        with mock.patch.object(packages, "packages_of", return_value=[PackagePages]):
            clone = compat.copy_with_pages(site._registry[Supplier], compat.ModelPages)
        self.assertIsInstance(clone, (PackagePages, RowsAdmin, compat.ModelPages))
        self.assertIs(clone.model, Supplier)

    def test_a_long_help_text_over_a_column(self):
        order = Order.objects.create(customer=Customer.objects.create(company="Ada"))
        field = OrderLineInline.model._meta.get_field("quantity")
        for text, folded in [("In boxes. " * 5, False), ("In boxes. " * 20, True)]:
            with mock.patch.object(field, "help_text", text):
                page = self.client.get(f"/admin/shop/order/{order.pk}/change/")
            self.assertContains(page, text.strip())
            self.assertEqual("<summary>Help</summary>" in page.content.decode(), folded)

    def test_passwords_in_addresses(self):
        for text, shown in [
            ("imap://anna:pw/1@x.org", "imap://anna:pw/1@x.org"),
            ("imap://anna:p%2Fw@x.org/in", "imap://anna:…@x.org/in"),
            ("redis://:pw@x.org", "redis://:…@x.org"),
            ("https://x.org:80/a@b", "https://x.org:80/a@b"),
        ]:
            self.assertEqual(changes.full_text(forms.CharField(), text), shown)

    def test_a_change_at_the_end_of_a_long_text(self):
        text = "word " * 60
        old, new = changes.around_change(text + "red bikes", text + "blue bikes")
        self.assertEqual(old[-9:], "red bikes")
        self.assertEqual(new[-10:], "blue bikes")
        self.assertTrue(old.startswith("…word"))
        self.assertLessEqual(max(len(old), len(new)), changes.LONGEST)
        # Without a space to begin at.
        old, new = changes.around_change("x" * 300 + "a", "x" * 300 + "b")
        self.assertEqual((old[-1], new[-1]), ("a", "b"))
        self.assertEqual(changes.around_change("a", "b"), ("a", "b"))

    def test_the_link_of_a_row_that_can_only_be_viewed(self):
        class ProductInline(admin.TabularInline):
            model = Product
            fields = ["name"]
            show_change_link = True

        patch_admin(self, SupplierAdmin, inlines=[ProductInline])
        supplier = Supplier.objects.create(name="Acme")
        Product.objects.update(supplier=supplier)
        link = f'<a href="/admin/shop/product/{self.product.pk}/change/">%s</a>'
        url = f"/admin/shop/supplier/{supplier.pk}/change/"
        self.assertContains(self.client.get(url), link % "Edit")
        with mock.patch.object(
            ProductAdmin, "has_change_permission", lambda *args: False
        ):
            self.assertContains(self.client.get(url), link % "View")


class LargeProjectTests(AdminTestCase):
    """From trying it in projects with large tables."""

    def test_no_actions_on_every_page(self):
        for number in range(3):
            Shipper.objects.create(name=f"S{number}")
        url = "/admin/shop/shipper/"
        values = {"list_per_page": 2, "actions": ["delete_selected"]}
        with mock.patch.multiple(ShipperAdmin, create=True, **values):
            self.assertContains(self.client.get(url), "br-selection#selectAcross")
            with mock.patch.object(
                ShipperAdmin, "actions_selection_counter", False, create=True
            ):
                page = self.client.get(url)
        self.assertContains(page, "br-selection-bar")
        self.assertNotContains(page, "br-selection#selectAcross")

    def test_a_paginator_with_only_what_django_asks_for(self):
        class Plain:
            def __init__(self, objects, per_page, *args, **kwargs):
                self.objects, self.per_page = objects, per_page
                self.count = objects.count()
                self.num_pages = -(-self.count // per_page)

            def page(self, number):
                start = (number - 1) * self.per_page
                return Page(self.objects[start : start + self.per_page], number, self)

        for number in range(5):
            Shipper.objects.create(name=f"S{number}")
        with mock.patch.multiple(
            ShipperAdmin, create=True, paginator=Plain, list_per_page=2
        ):
            page = self.client.get("/admin/shop/shipper/?p=2")
        self.assertContains(page, 'id="page-next"')

    def test_live_updates_of_a_proxy(self):
        class Special(Shipper):
            class Meta:
                proxy = True
                app_label = "shop"

        shipper = Shipper.objects.create(name="S")
        special = Special.objects.get(pk=shipper.pk)
        with mock.patch.object(ShipperAdmin, "get_object", return_value=special):
            page = self.client.get(f"/admin/shop/shipper/{shipper.pk}/change/")
            note = re.search('data-br-live-note-value="([^"]+)', page.text)[1]
            response = self.client.post(
                "/admin/live/",
                json.dumps({"note": note}),
                content_type="application/json",
                HTTP_X_BACKROOM_LIVE="1",
            )
        self.assertEqual(response.status_code, 200)

    def test_one_warning_for_one_cause(self):
        class Base(admin.ModelAdmin):
            change_form_template = "theirs.html"

        sites = [admin.AdminSite()]
        for model in (Shipper, Order, Product, Customer):
            sites[0].register(model, type(f"{model.__name__}Admin", (Base,), {}))
        with mock.patch.object(checks, "registered_sites", return_value=sites):
            (problem,) = check_model_admins(None)
        self.assertEqual(problem.obj, Base)
        self.assertIn("OrderAdmin", problem.msg)
        self.assertIn("and 1 more are Django's own", problem.msg)


class ProductForm(forms.ModelForm):
    """With a value from another table, as django-parler's forms have for each text."""

    about = forms.CharField(required=False, label="About the category")

    class Meta:
        model = Product
        fields = ["name", "category"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["about"] = self.instance.category.description

    def save(self, commit=True):
        category = self.instance.category
        category.description = self.cleaned_data["about"]
        category.save()
        return super().save(commit)


class ElsewhereTests(AdminTestCase):
    """Two people, and a text that isn't in the object's own row."""

    def setUp(self):
        super().setUp()
        Category.objects.update(description="old")
        patch_admin(self, ProductAdmin, form=ProductForm, inlines=[])
        patch_admin(self, ProductAdmin, fieldsets=None, fields=["name", "about"])
        patch_admin(self, ProductAdmin, conditional_fields={}, rich_text_fields=[])
        self.url = f"/admin/shop/product/{self.product.pk}/change/"
        self.opened = self.client.get(self.url).context["opened"]
        Category.objects.update(description="theirs")

    def save(self, **data):
        data = {"_opened": self.opened, "name": "Tea", "about": "old", **data}
        return self.client.post(self.url, data, follow=True)

    def stored(self):
        return Category.objects.get(pk=self.product.category_id).description

    def test_left_alone(self):
        self.assertContains(self.save(name="Mine"), "About the category: theirs")
        self.assertEqual(self.stored(), "theirs")
        self.assertEqual(Product.objects.get(pk=self.product.pk).name, "Mine")

    def test_changed_by_both(self):
        page = self.save(about="mine")
        self.assertContains(page, "Someone changed", status_code=422)
        self.assertContains(page, "theirs", status_code=422)
        self.assertEqual(self.stored(), "theirs")
        self.opened = page.context["opened"]
        self.assertEqual(self.save(about="mine").status_code, 200)
        self.assertEqual(self.stored(), "mine")

    def test_the_same_by_both(self):
        self.assertContains(self.save(about="theirs"), "was changed successfully")
        self.assertEqual(self.stored(), "theirs")

    def test_what_a_form_starts_with(self):
        members = forms.ModelMultipleChoiceField(User.objects.all())
        ana = User.objects.create(username="ana")
        entered = conflicts.as_entered
        self.assertEqual(
            entered(members, User.objects.filter(pk=ana.pk)), entered(members, [ana.pk])
        )
        self.assertEqual(entered(forms.BooleanField(), None), "False")
        self.assertEqual(entered(forms.CharField(), " a\r\nb"), "a\nb")
        # These would differ each time.
        self.assertIsNone(entered(forms.DateTimeField(), timezone.now))
        self.assertIsNone(entered(forms.CharField(), object()))

    def test_a_relation_that_keeps_its_text_elsewhere(self):
        class Text(models.ForeignKey):
            def save_form_data(self, instance, data): ...

        field = Text(Category, models.CASCADE, name="category")
        fields = [field if f.name == "category" else f for f in Product._meta.fields]
        with mock.patch.object(Product._meta, "concrete_fields", fields):
            self.assertFalse(conflicts.is_compared(Product, "category"))
            self.assertTrue(conflicts.is_compared(Product, "name"))


class Lookup(forms.Textarea):
    """Gets a key and shows the text that belongs to it, one box for each language."""

    def render(self, name, value, attrs=None, renderer=None):
        if isinstance(value, dict):  # The form comes back.
            text = value["en"]
        else:
            text = Category.objects.get(pk=value).description
        return super().render(f"{name}_en", text, attrs, renderer)

    def value_from_datadict(self, data, files, name):
        return {"en": data.get(f"{name}_en")}


class TextsField(forms.Field):
    widget = Lookup

    def clean(self, value):
        return value


class LookupForm(forms.ModelForm):
    category = TextsField(label="About")

    class Meta:
        model = Product
        fields = ["name", "category"]


class Texts(ForwardManyToOneDescriptor):
    """Assigning texts writes them to the other table."""

    def __set__(self, instance, value):
        if not isinstance(value, dict):
            return super().__set__(instance, value)
        pk = instance.category_id
        Category.objects.filter(pk=pk).update(description=value["en"])


class LookedUpTests(AdminTestCase):
    """The same with a relation whose key stays, and whose box looks the text up."""

    def setUp(self):
        super().setUp()
        Category.objects.update(description="old & <new>")
        field = Product._meta.get_field("category")
        for patch in (
            mock.patch.object(field, "forward_related_accessor_class", Texts),
            mock.patch.object(Product, "category", Texts(field)),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        patch_admin(self, ProductAdmin, form=LookupForm, inlines=[])
        patch_admin(self, ProductAdmin, fieldsets=None, fields=["name", "category"])
        patch_admin(self, ProductAdmin, conditional_fields={}, rich_text_fields=[])
        patch_admin(self, ProductAdmin, autocomplete_fields=[], raw_id_fields=[])
        self.url = f"/admin/shop/product/{self.product.pk}/change/"
        page = self.client.get(self.url)
        self.assertContains(page, 'name="category_en"')
        self.opened = page.context["opened"]

    def save(self, text):
        data = {"_opened": self.opened, "name": "Tea", "category_en": text}
        return self.client.post(self.url, data, follow=True)

    def stored(self):
        return Category.objects.get(pk=self.product.category_id).description

    def test_left_alone(self):
        Category.objects.update(description="theirs")
        self.assertContains(self.save("old & <new>"), "About: theirs")
        self.assertEqual(self.stored(), "theirs")
        self.assertEqual(Product.objects.get(pk=self.product.pk).name, "Tea")

    def test_only_mine(self):
        page = self.save("mine")
        self.assertEqual(len(list(page.context["messages"])), 1)
        self.assertEqual(self.stored(), "mine")

    def test_changed_by_both(self):
        Category.objects.update(description="theirs")
        page = self.save("mine")
        self.assertContains(page, "Someone changed", status_code=422)
        self.assertContains(page, "theirs", status_code=422)
        self.assertEqual(self.stored(), "theirs")

    def test_what_a_browser_would_send(self):
        boxes = conflicts.Boxes()
        boxes.feed(
            '<input name="a" value="1"><input name="b" type="checkbox">'
            '<input name="c" type="radio" value="2" checked>'
            '<select name="d"><option value="3"><option value="4" selected></select>'
            '<textarea name="e">x &amp; y</textarea><input value="no name">'
        )
        expected = {"a": ["1"], "c": ["2"], "d": ["4"], "e": ["x & y"]}
        self.assertEqual(boxes.found, expected)


class TwoListsTests(SimpleTestCase):
    def replaced(self, widget):
        class Form(forms.Form):
            tags = forms.MultipleChoiceField(choices=[("1", "One")], widget=widget)

        form = Form()
        replace_widgets(form)
        return form["tags"]

    def test_of_the_project(self):
        class Mine(FilteredSelectMultiple):
            class Media:
                js = ["mine.js"]

            def get_context(self, name, value, attrs):
                context = super().get_context(name, value, attrs)
                context["widget"]["attrs"].update({"data-mine": "1"})
                return context

        box = self.replaced(Mine("tags", False))
        self.assertIsInstance(box.field.widget, Mine)
        text = str(box)
        self.assertIn("br-picker", text)
        self.assertIn('data-mine="1"', text)
        self.assertNotIn("selectfilter", text)
        self.assertIn("mine.js", str(box.field.widget.media))

    def test_with_something_around_it(self):
        class Mine(FilteredSelectMultiple):
            def render(self, name, value, attrs=None, renderer=None):
                box = super().render(name, value, attrs, renderer)
                return format_html('<div class="mine">{}</div>', box)

        text = str(self.replaced(Mine("tags", False)))
        self.assertTrue(text.startswith('<div class="mine">'))
        self.assertIn("br-picker", text)

    def test_drawn_in_another_way(self):
        class Mine(FilteredSelectMultiple):
            template_name = "mine.html"

        self.assertIs(type(self.replaced(Mine("tags", False)).field.widget), Mine)


class HashedFilesTests(SimpleTestCase):
    def test_check_before_collectstatic(self):
        """Asking for a hashed file's address fails until there's a list of them."""
        # An admin site of another test is there until Python tidies up.
        gc.collect()
        with mock.patch.object(
            staticfiles_storage, "url", side_effect=ValueError("Missing entry")
        ):
            self.assertEqual(check_model_admins(None), [])

            class StaticAdmin(SupplierAdmin):
                @property
                def media(self):
                    return forms.Media(js=[static("shop/menu.js")])

            found = checks.scripts_without_jquery(StaticAdmin(Supplier, admin.site))
            self.assertEqual(list(found), [])


class TreeTests(SimpleTestCase):
    def test_rows_inside_each_other(self):
        """Two moves at the same moment can do that. The page must still come."""
        one, two = Category(pk=1), Category(pk=2)

        class Loop(Tree):
            def parents(self, rows, nodes):
                return {node.pk: two if node == one else one for node in nodes}

        paths = Loop(SimpleNamespace(model=Category)).paths(None, [one])
        self.assertEqual(paths, {1: [one, two]})
