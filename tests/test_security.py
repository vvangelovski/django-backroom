"""What a user may not learn or do, although a page of ours could let them."""

import html
import json
import re
from unittest import mock

import django
from django import forms
from django.contrib import admin
from django.contrib.admin import AdminSite
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseForbidden
from django.test import override_settings
from django.urls import path, re_path
from shop.models import Category, Customer, Order, OrderLine, Product, Supplier

from backroom import site_urls

from .test_overrides import OverrideTestCase, Urls


class Unreadable(forms.TextInput):
    def format_value(self, value):
        return ""


class SecretForm(forms.ModelForm):
    """``website`` can be set, but not read."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["website"].widget = forms.PasswordInput()


class SecretTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        Supplier.objects.update(website="https://s3cret.example")
        self.supplier = Supplier.objects.get()
        self.url = f"/admin/shop/supplier/{self.supplier.pk}/change/"

    def data(self, **changes):
        return {"name": "Changed", "country": "Oman", "website": "", **changes}

    def assertKept(self, readable=False, **options):
        attributes = {"fields": ["name", "country", "website"], **options}
        self.mount((Supplier, type("SecretAdmin", (admin.ModelAdmin,), attributes)))
        opened = self.client.get(self.url).context["opened"]
        self.assertEqual("website" in json.loads(opened), readable)
        opened = json.dumps({**json.loads(opened), "website": "0", "name": "0"})
        response = self.client.post(self.url, {**self.data(), "_opened": opened})
        self.assertContains(response, "Someone changed", status_code=422)
        self.assertNotIn("s3cret", response.text)
        self.client.post(self.url, self.data(website="https://changed.example"))
        page = self.client.get(self.url.replace("change", "history")).text
        self.assertIn("Changed", page)
        self.assertNotIn("s3cret", page)
        self.assertNotIn("changed.example", page)

    def test_password_boxes(self):
        self.assertKept(form=SecretForm)

    def test_widgets_that_show_nothing(self):
        def formfield_for_dbfield(self, field, request, **kwargs):
            if field.name == "website":
                kwargs["widget"] = Unreadable
            return admin.ModelAdmin.formfield_for_dbfield(
                self, field, request, **kwargs
            )

        self.assertKept(formfield_for_dbfield=formfield_for_dbfield)

    def test_by_choice(self):
        self.assertKept(readable=True, secret_fields=["website"])

    def test_a_form_that_shows_something_else(self):
        class Masked(forms.ModelForm):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.initial["website"] = "****"

        self.assertKept(form=Masked, secret_fields=["website"])

    def test_an_old_secret_is_not_put_back(self):
        """Someone changed the token while the form was open, and it was sent with it."""
        attributes = {"fields": ["name", "website"], "secret_fields": ["website"]}
        self.mount((Supplier, type("SecretAdmin", (admin.ModelAdmin,), attributes)))
        opened = self.client.get(self.url).context["opened"]
        old = self.supplier.website
        Supplier.objects.update(website="https://rotated.example")
        data = {"name": "Mine", "website": old, "_opened": opened}
        page = self.client.post(self.url, data, follow=True)
        self.supplier.refresh_from_db()
        self.assertEqual(self.supplier.name, "Mine")
        self.assertEqual(self.supplier.website, "https://rotated.example")
        self.assertContains(page, "Website: …")
        # Both changed it.
        Supplier.objects.update(website="https://again.example")
        data["website"] = "https://mine.example"
        page = self.client.post(self.url, data)
        self.assertContains(page, "Someone changed", status_code=422)
        self.assertNotContains(page, "again.example", status_code=422)

    def test_names(self):
        from backroom.changes import is_secret_name

        secret = [
            "email_box_pass",
            "api_key",
            "key",
            "access_key_id",
            "credential",
            "pin",
            "door_pin",
            "otp",
        ]
        for name in secret:
            self.assertTrue(is_secret_name(name, None), name)
        for name in (
            "shipping",
            "passenger",
            "bypass",
            "pinned",
            "opinion",
            "keyword",
            "name",
        ):
            self.assertFalse(is_secret_name(name, None), name)

    def test_rows(self):
        class Lines(admin.TabularInline):
            model = Product
            fields = ["name"]
            secret_fields = ["name"]
            extra = 0

        class SupplierAdmin(admin.ModelAdmin):
            fields = ["name"]
            inlines = [Lines]

        self.mount((Supplier, SupplierAdmin))
        response = self.client.post(
            self.url,
            {
                "name": "Changed",
                "_opened": '{"name": "0", "product_set-": "0"}',
                "product_set-TOTAL_FORMS": 1,
                "product_set-INITIAL_FORMS": 1,
                "product_set-0-id": self.product.pk,
                "product_set-0-supplier": self.supplier.pk,
                "product_set-0-name": "Changed",
            },
        )
        labels = [label for label, _value in response.context["conflicts"]]
        self.assertEqual(labels, ["name"])


class DigestTests(OverrideTestCase):
    def opened(self, url):
        return json.loads(self.client.get(url).context["opened"])

    def test_cannot_be_compared(self):
        """Equal values look different on another object, or to another user."""
        other = Category.objects.create(name="Other", slug="other")
        first = f"/admin/shop/category/{self.category.pk}/change/"
        mine = self.opened(first)
        self.assertEqual(mine, self.opened(first))
        theirs = self.opened(f"/admin/shop/category/{other.pk}/change/")
        self.assertNotEqual(mine["description"], theirs["description"])
        self.login_with("view_category", "change_category")
        self.assertNotEqual(mine["name"], self.opened(first)["name"])


class RowButtonTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="B")
        self.order = Order.objects.create(customer=customer)

    def button(self):
        page = self.client.get("/admin/shop/order/").text
        pattern = rf'formaction="([^"]*mark_shipped/{self.order.pk}/[^"]*)"'
        return html.unescape(re.search(pattern, page)[1])

    def press(self, button):
        self.client.post(button)
        self.order.refresh_from_db()
        return self.order.status

    def test_nothing_changed(self):
        self.assertEqual(self.press(self.button()), "shipped")

    def test_lines_changed(self):
        """The order itself is the same, but the log says it was saved."""
        line = OrderLine.objects.create(
            order=self.order, product=self.product, unit_price=1
        )
        button = self.button()
        data = {
            "customer": self.order.customer_id,
            "status": "open",
            "ordered": self.order.ordered,
            "lines-TOTAL_FORMS": 1,
            "lines-INITIAL_FORMS": 1,
            "lines-0-id": line.pk,
            "lines-0-order": self.order.pk,
            "lines-0-product": self.product.pk,
            "lines-0-unit_price": "1.00",
            "lines-0-quantity": 2,
            "lines-0-position": 0,
        }
        url = f"/admin/shop/order/{self.order.pk}/change/"
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.press(button), "open")
        self.assertEqual(self.press(self.button()), "shipped")

    def test_malformed(self):
        address = self.button().partition("?")[0]
        for seen in ("x", "x.y", ".", f"x.{'9' * 40}"):
            self.assertEqual(self.press(f"{address}?_seen={seen}"), "open")


class HistoryTests(OverrideTestCase):
    def test_rows_that_are_kept_from_a_user(self):
        class Lines(admin.TabularInline):
            model = Product
            fields = ["name"]
            extra = 0

            def get_queryset(self, request):
                products = super().get_queryset(request)
                if request.user.is_superuser:
                    return products
                return products.exclude(status="draft")

        class SupplierAdmin(admin.ModelAdmin):
            fields = ["name"]
            inlines = [Lines]

        self.mount((Supplier, SupplierAdmin))
        supplier = self.product.supplier
        url = f"/admin/shop/supplier/{supplier.pk}"
        data = {
            "name": supplier.name,
            "product_set-TOTAL_FORMS": 1,
            "product_set-INITIAL_FORMS": 1,
            "product_set-0-id": self.product.pk,
            "product_set-0-supplier": supplier.pk,
            "product_set-0-name": "Merger",
        }
        self.assertRedirects(
            self.client.post(f"{url}/change/", data), "/admin/shop/supplier/"
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Merger")
        old = "Mountain tea"
        self.assertContains(self.client.get(f"{url}/history/"), old)
        self.login_with("view_supplier", "view_product")
        Product.objects.update(status="published")
        self.assertContains(self.client.get(f"{url}/history/"), old)
        Product.objects.update(status="draft")
        self.assertNotContains(self.client.get(f"{url}/history/"), old)


def superusers_only(view):
    def inner(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return inner


class GuardTests(OverrideTestCase):
    """Checks that a project puts in its URL patterns."""

    def test_around_a_page_of_a_model(self):
        class Guarded(admin.ModelAdmin):
            def get_urls(self):
                guarded = self.admin_site.admin_view(superusers_only(self.delete_view))
                name = "shop_category_delete"
                url = path("<path:object_id>/delete/", guarded, name=name)
                return [url, *super().get_urls()]

        self.mount((Category, Guarded))
        category = Category.objects.create(name="Empty", slug="empty")
        url = f"/admin/shop/category/{category.pk}/delete/"
        self.assertOwnPage(self.client.get(url))
        self.login_with("view_category", "delete_category")
        self.assertOwnPage(self.client.post(url, {"post": "yes"}), status=403)
        self.assertTrue(Category.objects.filter(pk=category.pk).exists())
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.superuser)
        self.client.post(url, {"post": "yes"})
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())

    def test_a_page_left_out(self):
        class NoAdding(admin.ModelAdmin):
            def get_urls(self):
                return [u for u in super().get_urls() if u.name != "shop_category_add"]

        self.mount((Category, NoAdding))
        # What's left is the short address of an object called "add".
        response = self.client.get("/admin/shop/category/add/")
        self.assertRedirects(
            response,
            "/admin/shop/category/add/change/",
            fetch_redirect_response=False,
        )

    def test_nothing_of_djangos_looks_like_the_projects(self):
        from backroom import compat

        site = AdminSite()
        site.register(Category)
        site.register(User)
        found = compat.model_urls(site._registry[Category])
        pages = ["changelist", "add", "history", "delete", "change", "short"]
        if django.VERSION < (3, 2):
            pages.insert(2, "autocomplete")
        self.assertEqual([page for page, _pattern in found], pages)

        class OwnSite(AdminSite):
            def get_urls(self):
                return super().get_urls()

        site = OwnSite()
        site.register(Category)
        self.assertEqual(compat.custom_site_urls(site), [])

    def test_around_a_page_of_the_site(self):
        class Guarded(AdminSite):
            def get_urls(self):
                def refuse(request):
                    return HttpResponseForbidden("guard")

                view = self.admin_view(refuse)
                url = path("password_change/", view, name="password_change")
                return [url, *super().get_urls()]

        self.mount((Category, admin.ModelAdmin), site_class=Guarded)
        response = self.client.get("/admin/password_change/")
        self.assertContains(response, "guard", status_code=403)

    def test_replaced_on_the_instance(self):
        def make():
            site = AdminSite()
            usual = site.admin_view

            def admin_view(view, cacheable=False):
                inner = usual(view, cacheable)

                def guarded(request, *args, **kwargs):
                    if "guard" in request.GET:
                        return HttpResponseForbidden("guard")
                    return inner(request, *args, **kwargs)

                return guarded

            site.admin_view = admin_view
            return site

        self.mount((Category, admin.ModelAdmin), site_class=make)
        self.assertOwnPage(self.client.get("/admin/shop/category/"))
        response = self.client.get("/admin/shop/category/?guard")
        self.assertContains(response, "guard", status_code=403)


class LookUpTests(OverrideTestCase):
    url = "/admin/autocomplete/?app_label=shop&model_name=product&field_name=supplier"

    class SupplierAdmin(admin.ModelAdmin):
        search_fields = ["name"]

    def test_overridden_view(self):
        class Guarded(AdminSite):
            def autocomplete_view(self, request):
                if not request.user.is_superuser:
                    raise PermissionDenied
                return super().autocomplete_view(request)

        self.mount((Supplier, self.SupplierAdmin), site_class=Guarded)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.login_with("view_supplier", "view_product")
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_key_that_is_kept_out_of_the_admin(self):
        with mock.patch.object(
            self.SupplierAdmin, "to_field_allowed", lambda *args: False
        ):
            self.mount((Supplier, self.SupplierAdmin))
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_search_fields_for_some(self):
        class ForSome(admin.ModelAdmin):
            def get_search_fields(self, request):
                return ["name"] if request.user.is_superuser else []

        self.mount((Supplier, ForSome))
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.login_with("view_supplier")
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_pages(self):
        self.mount((Supplier, self.SupplierAdmin))
        for page in ("0", "-1", "x", "9" * 30):
            response = self.client.get(f"{self.url}&page={page}")
            self.assertEqual(len(response.json()["results"]), 1, page)

    def test_own_paginator(self):
        calls = []

        class Counting(Paginator):
            def get_page(self, number):
                calls.append(number)
                return super().get_page(number)

        class Own(self.SupplierAdmin):
            paginator = Counting

        self.mount((Supplier, Own))
        response = self.client.get(f"{self.url}&page=1")
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(calls, ["1"])


class SameSiteTests(OverrideTestCase):
    """A project's pattern for the admin may match an address with something before it."""

    def test_a_page_never_leads_to_another_site(self):
        class Editable(admin.ModelAdmin):
            list_display = ["pk", "company"]
            list_editable = ["company"]
            list_per_page = 1

        Customer.objects.create(company="Another")
        customer = Customer.objects.create(company="Alice")
        site = admin.AdminSite()
        site.register(Customer, Editable)
        urls = Urls(re_path("admin/", site_urls(site)))
        action = {"action": "delete_selected", "index": "0"}
        rows = {
            "_save": "1",
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 1,
            "form-0-id": customer.pk,
            "form-0-company": "Bob",
        }
        start = "//elsewhere.example/admin/shop/customer"
        with override_settings(ROOT_URLCONF=urls):
            for name, address, data in [
                ("filter", f"{start}/?nope__x=1", None),
                ("page", f"{start}/?p=99", None),
                ("slash", start, None),
                ("action", f"{start}/", action),
                ("rows", f"{start}/", rows),
            ]:
                with self.subTest(name):
                    # The client would take the first part for the name of the site.
                    request = {"PATH_INFO": address.partition("?")[0]}
                    request["QUERY_STRING"] = address.partition("?")[2]
                    if data is None:
                        response = self.client.get("/", **request)
                    else:
                        response = self.client.post("/", data, **request)
                    self.assertIn(response.status_code, (301, 302))
                    self.assertTrue(
                        response["Location"].startswith("/%2Felsewhere.example/admin/"),
                        response["Location"],
                    )
        customer.refresh_from_db()
        self.assertEqual(customer.company, "Bob")


class NameTests(OverrideTestCase):
    def test_owner_of_something_in_the_way(self):
        customer = Customer.objects.create(company="Alice")
        order = Order.objects.create(customer=customer)
        OrderLine.objects.create(order=order, product=self.product, unit_price=1)
        url = f"/admin/shop/product/{self.product.pk}/delete/"
        self.assertContains(self.client.get(url), str(order))
        self.login_with("view_product", "delete_product")
        self.assertNotContains(self.client.get(url), str(order))

    def test_raw_ids(self):
        class ProductAdmin(admin.ModelAdmin):
            fields = ["tags"]
            raw_id_fields = ["tags"]

        self.mount((Product, ProductAdmin), (type(self.tag), admin.ModelAdmin))
        self.product.tags.set([self.tag])
        url = f"/admin/shop/product/{self.product.pk}/change/"
        name = f'/{self.tag.pk}/change/">{self.tag}</a>'
        self.assertContains(self.client.get(url), name)
        self.login_with("view_product", "change_product")
        self.assertNotContains(self.client.get(url), name)

    def test_raw_ids_that_the_related_admin_hides(self):
        class ProductAdmin(admin.ModelAdmin):
            fields = ["name", "tags"]
            raw_id_fields = ["tags"]

        class TagAdmin(admin.ModelAdmin):
            def get_queryset(self, request):
                return super().get_queryset(request).exclude(name="Hidden")

        hidden = type(self.tag).objects.create(name="Hidden")
        self.mount((Product, ProductAdmin), (type(self.tag), TagAdmin))
        url = f"/admin/shop/product/{self.product.pk}/change/"
        data = {"name": "", "tags": f"{self.tag.pk},{hidden.pk}"}
        response = self.client.post(url, data)
        self.assertContains(response, f'/change/">{self.tag}</a>', status_code=422)
        self.assertNotContains(response, "Hidden", status_code=422)


class FileTests(OverrideTestCase):
    def test_links_to_files_are_not_for_turbo(self):
        class ProductAdmin(admin.ModelAdmin):
            fields = readonly_fields = ["image"]
            list_display = ["name", "image"]

        self.mount((Product, ProductAdmin))
        Product.objects.update(image="products/a.html")
        for page in ("", f"{self.product.pk}/change/"):
            response = self.client.get(f"/admin/shop/product/{page}")
            self.assertContains(
                response, '<a data-turbo="false" href="/media/products/a.html">'
            )
            self.assertContains(response, '<meta name="turbo-root" content="/admin/">')

    def test_only_pages_are_marked(self):
        class Own(admin.ModelAdmin):
            def get_urls(self):
                def show(request, kind):
                    response = HttpResponse("<p>Hello</p>")
                    if kind == "file":
                        response["Content-Disposition"] = "inline; filename=a.html"
                    return response

                return [path("own/<str:kind>/", show), *super().get_urls()]

        self.mount((Category, Own))
        for page, is_page in (("", True), ("own/page/", True), ("own/file/", False)):
            response = self.client.get(f"/admin/shop/category/{page}")
            self.assertEqual("X-Backroom" in response.headers, is_page, page)
