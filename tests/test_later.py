"""Inlines with ``lazy = True``. What matters most is that saving never loses a row."""

import json
import re
from types import SimpleNamespace
from unittest import mock

from django import forms
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, models
from django.forms.models import BaseInlineFormSet
from django.test import SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext, isolate_apps
from shop.admin import OrderAdmin
from shop.models import Customer, Order, OrderLine, Product

from backroom.copies import copy_row

from .test_forms import patch_admin
from .test_views import AdminTestCase

FRAME = {"HTTP_TURBO_FRAME": "inline-lines"}


class Checked(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if not any(form.cleaned_data for form in self.forms):
            raise forms.ValidationError("Add a line first.")


class Lines(admin.TabularInline):
    model = OrderLine
    formset = Checked
    lazy = True
    extra = 0
    min_num = 1

    def get_formset(self, request, obj=None, **kwargs):
        return super().get_formset(request, obj, validate_min=True, **kwargs)


class LaterTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Bistro Lumen")
        self.order = Order.objects.create(customer=customer)
        for number in range(3):
            self.add_line(f"Jar {number}", number + 1)
        self.url = f"/admin/shop/order/{self.order.pk}/change/"
        patch_admin(self, OrderAdmin, inlines=[Lines], save_as=True)

    def add_line(self, name, price):
        product = Product.objects.create(
            name=name, category=self.category, unit_price=1
        )
        return self.order.lines.create(product=product, unit_price=price)

    def values(self, order=None):
        lines = (order or self.order).lines.order_by("pk")
        return [(int(line.unit_price), line.quantity) for line in lines]

    def sent(self, response):
        """The inputs of a page, as a browser would send them."""
        found = {}
        html = re.sub(r"(?s)<template.*?</template>", "", response.content.decode())
        for tag in re.findall(r"<input[^>]*>", html):
            values = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
            if values.get("type") != "checkbox" and "name" in values:
                text = values.get("value", "").replace("&quot;", '"')
                found[values["name"]] = text
        for name, body in re.findall(r'(?s)<select name="([\w-]+)".*?>(.*?)<', html):
            chosen = re.search(r'value="([^"]*)" selected', body)
            found[name] = chosen[1] if chosen else ""
        for name in list(found):
            if name.endswith("-product"):
                key = found[name.replace("-product", "-id")]
                found[name] = OrderLine.objects.get(pk=key).product_id
        return {
            **found,
            "customer": self.order.customer_id,
            "status": "open",
            "ordered": "2026-12-20",
        }

    def opened(self, response=None):
        """What a form holds once someone has opened the inline."""
        data = self.sent(response or self.client.get(self.url))
        self.assertIn("lines-_closed", data)
        del data["lines-_closed"]
        rows = self.client.get(f"{self.url}?_inline=lines", **FRAME)
        self.assertEqual(rows.status_code, 200)
        return {**self.sent(rows), **data}

    def test_page_comes_without_the_rows(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url)
        self.assertNotContains(response, "lines-0-")
        self.assertNotContains(response, "lines-TOTAL_FORMS")
        self.assertContains(
            response, '<input type="hidden" name="lines-_closed" value="3">', html=True
        )
        self.assertContains(response, 'src="?_inline=lines"')
        self.assertNotIn("lines-", json.loads(response.context["opened"]))
        asked = [q["sql"] for q in queries if 'FROM "shop_orderline"' in q["sql"]]
        self.assertEqual(len(asked), 1, asked)
        self.assertIn("COUNT", asked[0])

    def test_rows_come_when_asked_for(self):
        response = self.client.get(f"{self.url}?_inline=lines", **FRAME)
        self.assertContains(response, 'id="inline-lines"')
        self.assertContains(response, 'name="lines-2-unit_price"')
        self.assertContains(response, "lines-TOTAL_FORMS")
        self.assertNotContains(response, "_closed")
        self.assertNotContains(response, "<h1")
        self.assertNotContains(response, 'name="customer"')

    def test_saving_leaves_unopened_rows_alone(self):
        data = {**self.sent(self.client.get(self.url)), "status": "shipped"}
        seen = []

        def save_related(model_admin, request, form, formsets, change):
            for formset in formsets:
                formset.save(commit=False)
                seen.append(
                    [
                        formset.is_valid(),
                        formset.cleaned_data,
                        formset.new_objects,
                        formset.changed_objects,
                        formset.deleted_objects,
                        formset.deleted_forms,
                        formset.ordered_forms if formset.can_order else [],
                        formset.non_form_errors(),
                    ]
                )
                formset.save()
                formset.save_m2m()

        data["shipped"] = "2026-12-24"
        with mock.patch.object(OrderAdmin, "save_related", save_related):
            response = self.client.post(self.url, data)
        self.assertRedirects(response, "/admin/shop/order/")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "shipped")
        self.assertEqual(self.values(), [(1, 1), (2, 1), (3, 1)])
        self.assertEqual(seen, [[True, [], [], [], [], [], [], []]])
        self.assertNotIn("line", LogEntry.objects.get().get_change_message())

    def test_opened_rows_are_saved(self):
        data = self.opened()
        data.update({"lines-0-quantity": 7, "lines-1-DELETE": "on"})
        juice = Product.objects.create(
            name="Juice", category=self.category, unit_price=1
        )
        data.update(
            {
                "lines-TOTAL_FORMS": 4,
                "lines-3-product": juice.pk,
                "lines-3-unit_price": 9,
                "lines-3-quantity": 2,
                "lines-3-position": 0,
            }
        )
        response = self.client.post(self.url, data)
        self.assertRedirects(response, "/admin/shop/order/")
        self.assertEqual(self.values(), [(1, 7), (3, 1), (9, 2)])

    def test_opened_rows_are_checked(self):
        data = self.opened()
        for number in range(3):
            data[f"lines-{number}-DELETE"] = "on"
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(len(self.values()), 3)

    def assertRefused(self, data):
        try:
            response = self.client.post(self.url, data)
        except ValidationError:
            # Django before 3.2.
            pass
        else:
            self.assertEqual(response.status_code, 422)
        self.assertEqual(len(self.values()), 3)

    def test_only_an_object_that_exists_has_rows_to_leave_out(self):
        data = {"customer": self.order.customer_id, "status": "open"}
        data.update({"ordered": "2026-12-20", "lines-_closed": "3"})
        change, copy = self.url, {**data, "_saveasnew": "1"}
        for self.url, sent in [
            ("/admin/shop/order/add/", data),
            ("/admin/shop/order/add/", copy),
            ("/admin/shop/order/999999/change/", copy),
        ]:
            with self.subTest(self.url):
                self.assertRefused(sent)
                self.assertEqual(Order.objects.count(), 1)
        self.url = change

    def test_rows_missing_for_another_reason_are_a_mistake(self):
        data = self.sent(self.client.get(self.url))
        del data["lines-_closed"]
        self.assertRefused(data)

    def test_only_an_inline_with_the_option_can_be_closed(self):
        data = self.sent(self.client.get(self.url))
        with mock.patch.object(Lines, "lazy", False):
            self.assertRefused(data)

    def test_form_that_comes_back_unopened(self):
        data = {**self.sent(self.client.get(self.url)), "customer": ""}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'src="?_inline=lines"', status_code=422)
        data = self.sent(response)
        self.assertEqual(data["lines-_closed"], "3")
        # Now they open it.
        data = {**self.opened(response), "lines-2-quantity": 4}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.values(), [(1, 1), (2, 1), (3, 4)])

    def test_form_that_comes_back_opened(self):
        data = {**self.opened(), "customer": "", "lines-1-quantity": 8}
        response = self.client.post(self.url, data)
        self.assertContains(
            response, 'name="lines-1-quantity" value="8"', status_code=422
        )
        self.assertNotContains(response, "_closed", status_code=422)
        self.assertIn("lines-", json.loads(response.context["opened"]))
        self.assertEqual(
            self.client.post(self.url, self.sent(response)).status_code, 302
        )
        self.assertEqual(self.values(), [(1, 1), (2, 8), (3, 1)])

    def test_someone_else_changed_a_row(self):
        data = {**self.opened(), "lines-0-quantity": 5}
        self.order.lines.filter(unit_price=1).update(quantity=6)
        self.order.lines.filter(unit_price=2).update(quantity=9)
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 422)
        self.assertTrue(response.context["conflicts"])
        # They saw that, and save again.
        data = self.sent(response)
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.values(), [(1, 5), (2, 9), (3, 1)])

    def test_someone_else_changed_a_row_before_it_was_opened(self):
        page = self.client.get(self.url)
        self.order.lines.filter(unit_price=1).update(quantity=6)
        self.add_line("Late", 4)
        self.assertEqual(self.client.post(self.url, self.sent(page)).status_code, 302)
        self.assertEqual(self.values(), [(1, 6), (2, 1), (3, 1), (4, 1)])
        data = {**self.opened(page), "lines-0-quantity": 5}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.values()[0], (1, 5))

    def copy(self, data):
        response = self.client.post(self.url, {**data, "_saveasnew": "1"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.values(), [(1, 1), (2, 1), (3, 1)])
        return self.values(Order.objects.exclude(pk=self.order.pk).get())

    def test_copy_has_the_unopened_rows(self):
        data = self.sent(self.client.get(self.url))
        self.assertEqual(self.copy(data), [(1, 1), (2, 1), (3, 1)])

    def test_copy_has_the_opened_rows_once(self):
        data = {**self.opened(), "lines-1-quantity": 8, "lines-2-DELETE": "on"}
        self.assertEqual(self.copy(data), [(1, 1), (2, 8)])

    def test_copy_that_comes_back(self):
        data = {**self.sent(self.client.get(self.url)), "customer": ""}
        response = self.client.post(self.url, {**data, "_saveasnew": "1"})
        self.assertEqual(response.status_code, 422)
        data = self.sent(response)
        self.assertEqual(data["lines-_closed"], "3")
        with self.subTest("opened"):
            changed = {**self.opened(response), "lines-0-quantity": 5}
            self.assertEqual(self.copy(changed), [(1, 5), (2, 1), (3, 1)])
        Order.objects.exclude(pk=self.order.pk).delete()
        with self.subTest("not opened"):
            self.assertEqual(self.copy(data), [(1, 1), (2, 1), (3, 1)])

    def test_nothing_to_wait_for(self):
        response = self.client.get("/admin/shop/order/add/")
        self.assertContains(response, "lines-TOTAL_FORMS")
        self.order.lines.all().delete()
        response = self.client.get(self.url)
        self.assertContains(response, "lines-TOTAL_FORMS")
        self.add_line("One", 1)
        with mock.patch.object(Lines, "min_num", 2):
            response = self.client.get(self.url)
        self.assertContains(response, "lines-TOTAL_FORMS")

    def test_page_with_the_rows_open(self):
        # Where the link leads without JavaScript.
        response = self.client.get(f"{self.url}?_inline=lines")
        self.assertContains(response, "<h1")
        self.assertContains(response, 'name="lines-2-unit_price"')

    def test_in_pages(self):
        with mock.patch.object(Lines, "per_page", 2, create=True):
            data = self.opened()
            self.assertEqual(data["lines-TOTAL_FORMS"], "2")
            rows = self.client.get(f"{self.url}?_inline=lines&_popup=1", **FRAME)
            self.assertContains(rows, 'href="?_popup=1&amp;lines-page=2"')
            response = self.client.get(f"{self.url}?lines-page=2")
            self.assertContains(response, 'name="lines-0-unit_price" value="3')
            data["lines-0-quantity"] = 5
            self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.values(), [(1, 5), (2, 1), (3, 1)])

    def test_script_that_runs_once(self):
        class Scripted(Lines):
            class Media:
                js = ["shop/old.js"]

        patch_admin(self, OrderAdmin, inlines=[Scripted])
        self.assertContains(self.client.get(self.url), "lines-TOTAL_FORMS")

    def test_earlier_version(self):
        change_view = OrderAdmin.change_view

        def revert(self, request, object_id, form_url="", extra_context=None):
            return change_view(self, request, object_id, form_url, {"revert": True})

        patch_admin(self, OrderAdmin, change_view=revert)
        self.assertContains(self.client.get(self.url), "lines-TOTAL_FORMS")

    def test_same_checks_as_the_page(self):
        def refuse(self, request, *args, **kwargs):
            raise PermissionDenied

        patch_admin(self, OrderAdmin, change_view=refuse)
        response = self.client.get(f"{self.url}?_inline=lines", **FRAME)
        self.assertEqual(response.status_code, 403)

    def test_permissions(self):
        staff = User.objects.create_user("ben", is_staff=True)
        self.client.force_login(staff)
        address = f"{self.url}?_inline=lines"
        self.assertEqual(self.client.get(address, **FRAME).status_code, 403)

        def allow(name):
            staff.user_permissions.add(Permission.objects.get(codename=name))

        allow("change_order")
        self.assertNotContains(self.client.get(self.url), "inline-lines")
        self.assertEqual(self.client.get(address, **FRAME).status_code, 404)
        allow("view_orderline")
        self.assertContains(self.client.get(self.url), "inline-lines")
        response = self.client.get(address, **FRAME)
        self.assertContains(response, "Jar 1")
        self.assertNotContains(response, "lines-0-quantity")
        data = {**self.opened(), "lines-0-quantity": 99}
        self.client.post(self.url, data)
        self.assertEqual(self.values(), [(1, 1), (2, 1), (3, 1)])
        # Someone took the permission away while it was open.
        self.client.force_login(User.objects.get(is_superuser=True))
        data = self.opened()
        self.client.force_login(staff)
        response = self.client.post(self.url, data)
        self.assertEqual(self.values(), [(1, 1), (2, 1), (3, 1)])

    @override_settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=20)
    def test_more_values_than_django_takes(self):
        data = self.sent(self.client.get(self.url))
        self.assertEqual(self.client.post(self.url, data).status_code, 302)


class CopyRowTests(SimpleTestCase):
    @isolate_apps("shop")
    def test_a_model_that_extends_another(self):
        """With a key left over, the original would lose the row to its copy."""

        class Unit(models.Model):  # noqa: DJ008
            course = models.ForeignKey("shop.Order", models.CASCADE)

            class Meta:
                app_label = "shop"

        class Video(Unit):  # noqa: DJ008
            class Meta:
                app_label = "shop"

        class Trailer(Video):  # noqa: DJ008
            class Meta:
                app_label = "shop"

        row = Trailer(id=5, unit_ptr_id=5, video_ptr_id=5, course_id=1)
        row._state.adding = False
        with mock.patch.object(Trailer, "save", autospec=True) as save:
            copy_row(row, SimpleNamespace(name="course_id"), 2)
        copied = save.call_args[0][0]
        keys = (copied.id, copied.unit_ptr_id, copied.video_ptr_id)
        self.assertEqual((keys, copied.course_id), ((None, None, None), 2))
