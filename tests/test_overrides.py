"""Projects that change more of Django's admin than its options."""

import functools
import gc
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import AdminSite
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.template import TemplateDoesNotExist, engines
from django.template.response import TemplateResponse
from django.test import RequestFactory, override_settings
from django.urls import path
from django.utils.html import format_html
from shop.models import Category, Customer, Order, OrderLine, Product, Supplier

from backroom import compat, site_urls
from backroom.checks import (
    check_engines,
    check_model_admins,
    check_site,
    check_templates,
)
from backroom.site import BackroomSite

from . import since
from .test_views import AdminTestCase


class Urls:
    def __init__(self, *patterns):
        self.urlpatterns = list(patterns)


@contextmanager
def own_templates(files):
    with TemporaryDirectory() as folder:
        for name, text in files.items():
            page = Path(folder) / name
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text(text)
        (templates,) = settings.TEMPLATES
        with override_settings(TEMPLATES=[{**templates, "DIRS": [folder]}]):
            yield


class OverrideTestCase(AdminTestCase):
    def mount(self, *registrations, site_class=AdminSite, extra=()):
        site = site_class()
        for model, admin_class in registrations:
            site.register(model, admin_class)
        urls = Urls(path("admin/", site_urls(site)), *extra)
        override = override_settings(ROOT_URLCONF=urls)
        override.enable()
        self.addCleanup(override.disable)
        return site


class ModelViewTests(OverrideTestCase):
    def test_permission_check_in_an_overridden_view(self):
        class SuperusersOnly(admin.ModelAdmin):
            def change_view(self, request, object_id, form_url="", extra_context=None):
                if not request.user.is_superuser:
                    raise PermissionDenied
                return super().change_view(request, object_id, form_url, extra_context)

        self.mount((Category, SuperusersOnly))
        url = f"/admin/shop/category/{self.category.pk}/change/"
        data = {"name": "Renamed", "slug": "renamed"}
        self.login_with("view_category", "change_category")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.client.force_login(self.superuser)
        self.assertOwnPage(self.client.get(url))
        self.client.post(url, data)
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Renamed")

    def check_guard(self, model_admin):
        """Someone who may change orders, but whom the list or the form turns away."""
        User.objects.filter(is_superuser=False).delete()
        Order.objects.all().delete()
        customer = Customer.objects.create(company="Alice")
        order = Order.objects.create(customer=customer)
        self.mount((Order, model_admin), (Customer, admin.ModelAdmin))
        base = "/admin/shop/order"
        found = {}
        for who in ("clerk", "root"):
            if who == "clerk":
                self.login_with("view_order", "change_order")
            else:
                self.client.force_login(self.superuser)
            results = self.client.get("/admin/search/", {"term": "Alice"}).json()
            groups = [result["group"] for result in results["results"]]
            found[who] = {
                "search": "Orders" in groups,
                "details": self.client.get(
                    f"{base}/row-details/{order.pk}/"
                ).status_code,
            }
            for place in ("row", "object"):
                Order.objects.update(status="open")
                url = f"{base}/{place}-action/ship/{order.pk}/"
                self.client.post(url)
                order.refresh_from_db()
                found[who][place] = order.status == "shipped"
        self.assertEqual(
            found["root"], {"search": True, "details": 200, "row": True, "object": True}
        )
        return found["clerk"]

    def test_checks_apply_to_addresses_of_our_own(self):
        class Shipping(admin.ModelAdmin):
            search_fields = ["customer__company"]
            list_display = ["pk", "status"]
            row_details = ["customer"]
            row_actions = object_actions = ["ship"]

            def ship(self, request, obj):
                obj.status = "shipped"
                obj.save()

        class ListRaises(Shipping):
            def changelist_view(self, request, extra_context=None):
                if not request.user.is_superuser:
                    raise PermissionDenied
                response = super().changelist_view(request, extra_context)
                response.context_data["total"] = 1
                return response

        class ListRedirects(Shipping):
            def changelist_view(self, request, extra_context=None):
                if not request.user.is_superuser:
                    messages.error(request, "Not for you.")
                    return HttpResponseRedirect("/admin/")
                return super().changelist_view(request, extra_context)

        class ListInAddresses(Shipping):
            def get_urls(self):
                def check(request):
                    if not request.user.is_superuser:
                        raise PermissionDenied
                    return self.changelist_view(request)

                view = self.admin_site.admin_view(check)
                return [
                    path("", view, name="shop_order_changelist"),
                    *super().get_urls(),
                ]

        class Form(Shipping):
            def change_view(self, request, object_id, form_url="", extra_context=None):
                if not request.user.is_superuser:
                    raise PermissionDenied
                return super().change_view(request, object_id, form_url, extra_context)

        for guard in (ListRaises, ListRedirects, ListInAddresses):
            with self.subTest(guard.__name__):
                refused = {
                    "search": False,
                    "details": 403,
                    "row": False,
                    "object": True,
                }
                self.assertEqual(self.check_guard(guard), refused)
        # Searching must not leave a message for the next page.
        with self.subTest("messages"):
            self.check_guard(ListRedirects)
            self.client.force_login(User.objects.get(is_superuser=False))
            page = "/admin/password_change/"
            self.client.get(page)
            self.client.get("/admin/search/", {"term": "Alice"})
            self.assertNotContains(self.client.get(page), "Not for you.")
            self.client.get("/admin/shop/order/")
            self.assertContains(self.client.get(page), "Not for you.")
        self.assertEqual(
            self.check_guard(Form),
            {"search": True, "details": 200, "row": True, "object": False},
        )

    def test_a_list_that_starts_with_a_filter_refuses_nobody(self):
        class Filtered(admin.ModelAdmin):
            search_fields = ["name"]

            def changelist_view(self, request, extra_context=None):
                if not request.GET:
                    return HttpResponseRedirect(f"{request.path}?name=x")
                return super().changelist_view(request, extra_context)

        self.mount((Category, Filtered))
        term = {"term": self.category.name}
        found = self.client.get("/admin/search/", term).json()["results"]
        self.assertIn(self.category.name, [result["text"] for result in found])

    def test_work_around_every_view(self):
        calls = []

        class Around(admin.ModelAdmin):
            def changeform_view(self, request, object_id=None, *args, **kwargs):
                calls.append(("form", object_id))
                return super().changeform_view(request, object_id, *args, **kwargs)

            def changelist_view(self, request, extra_context=None):
                self.wanted = "shown"
                response = super().changelist_view(request, extra_context)
                calls.append(("list", response.context_data["cl"].result_count))
                return response

            def note(self, obj):
                # Fails unless changelist_view() ran first on this instance.
                return self.wanted

            list_display = ["name", "note"]

            def delete_view(self, request, object_id, extra_context=None):
                calls.append(("delete", object_id))
                return super().delete_view(request, object_id, extra_context)

            def history_view(self, request, object_id, extra_context=None):
                calls.append(("history", object_id))
                return super().history_view(
                    request, object_id, {"title": "What happened"}
                )

        self.mount((Category, Around))
        key = str(self.category.pk)
        for page in ("", "add/", f"{key}/change/", f"{key}/delete/", f"{key}/history/"):
            self.assertOwnPage(self.client.get(f"/admin/shop/category/{page}"))
        self.assertEqual(
            calls,
            [
                ("list", 1),
                ("form", None),
                ("form", key),
                ("delete", key),
                ("history", key),
            ],
        )
        response = self.client.get(f"/admin/shop/category/{key}/history/")
        self.assertContains(response, "What happened")

    def test_buttons_hidden_by_an_overridden_view(self):
        class NoAnother(admin.ModelAdmin):
            def change_view(self, request, object_id, form_url="", extra_context=None):
                extra_context = {
                    "show_save_and_add_another": False,
                    "show_delete": False,
                    "title": "Tidy up",
                }
                return super().change_view(request, object_id, form_url, extra_context)

        self.mount((Category, NoAnother))
        response = self.client.get(f"/admin/shop/category/{self.category.pk}/change/")
        self.assertContains(response, "Tidy up")
        self.assertContains(response, 'name="_continue"')
        self.assertNotContains(response, 'name="_addanother"')
        self.assertNotContains(response, "br-button-danger-quiet")

    def test_a_page_of_its_own(self):
        class Report(admin.ModelAdmin):
            def changelist_view(self, request, extra_context=None):
                template = engines["django"].from_string(
                    '{% extends "backroom/base.html" %}'
                    "{% block content %}own list{% endblock %}"
                )
                return TemplateResponse(request, template)

        self.mount((Category, Report))
        response = self.client.get("/admin/shop/category/")
        self.assertContains(response, "own list")
        self.assertContains(response, "<aside")

    def test_variables_on_pages_of_others(self):
        """django CMS, for one, has a "sidebar" of its own."""
        plain = "sidebar: {{ sidebar }}, opts: {{ opts }}."
        ours = (
            '{% extends "backroom/base.html" %}'
            "{% block content %}{{ opts.model_name }}, {{ title }}.{% endblock %}"
        )

        def page(source, make):
            def view(self, request):
                context = {**self.admin_site.each_context(request), "title": "Mine"}
                return make(request, engines["django"].from_string(source), context)

            return view

        def at_once(request, template, context):
            return HttpResponse(template.render(context, request))

        class Pages(admin.ModelAdmin):
            plain_later = page(plain, TemplateResponse)
            plain_at_once = page(plain, at_once)
            ours_later = page(ours, TemplateResponse)
            ours_at_once = page(ours, at_once)

            def get_urls(self):
                wrap = self.admin_site.admin_view
                return [
                    path("a/", wrap(self.plain_later)),
                    path("b/", wrap(self.plain_at_once)),
                    path("c/", wrap(self.ours_later)),
                    path("d/", wrap(self.ours_at_once)),
                    *super().get_urls(),
                ]

        self.mount((Category, Pages))
        for name in "ab":
            page = self.client.get(f"/admin/shop/category/{name}/")
            self.assertEqual(page.content.decode(), "sidebar: , opts: .")
        for name in "cd":
            page = self.client.get(f"/admin/shop/category/{name}/")
            self.assertContains(page, "category, Mine.")
            self.assertContains(page, 'href="/admin/shop/category/"')


@override_settings(BACKROOM={})
class SiteTests(OverrideTestCase):
    def test_what_is_set_on_the_site_later(self):
        site = self.mount((Category, admin.ModelAdmin))
        url = "/admin/shop/category/"
        self.assertEqual(self.client.get(url).status_code, 200)
        site.site_header = "Set later"
        self.assertContains(self.client.get("/admin/"), "Set later")
        site._registry[Category].has_view_permission = lambda request, obj=None: False
        site._registry[Category].has_change_permission = lambda request, obj=None: False
        self.assertEqual(self.client.get(url).status_code, 403)
        site.has_permission = lambda request: False
        self.assertEqual(self.client.get(url).status_code, 302)
        del site.has_permission
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_a_template_that_a_package_sets_on_the_site(self):
        site = self.mount((Category, admin.ModelAdmin))
        site.login_template = "registration/logged_out.html"
        self.client.logout()
        page = self.client.get("/admin/login/")
        self.assertTemplateUsed(page, "registration/logged_out.html")
        (problem,) = check_site(site)
        self.assertIn("login_template", problem.msg)

    def test_where_logging_out_leads(self):
        self.mount((Category, admin.ModelAdmin))
        with self.settings(LOGOUT_REDIRECT_URL="/bye/"):
            response = self.client.post("/admin/logout/")
        self.assertRedirects(response, "/bye/", fetch_redirect_response=False)

    def test_deleting_that_is_the_projects_own(self):
        class Trash(admin.ModelAdmin):
            def delete_model(self, request, obj):
                pass

            def delete_queryset(self, request, queryset):
                pass

        url = "/admin/shop/category/"
        empty = Category.objects.create(name="Empty", slug="empty")
        data = {"action": "delete_selected", "_selected_action": empty.pk}
        for model_admin, times in [(admin.ModelAdmin, 1), (Trash, 0)]:
            self.mount((Category, model_admin))
            pages = [
                self.client.get(f"{url}{empty.pk}/delete/"),
                self.client.post(url, data),
            ]
            for page in pages:
                self.assertContains(page, "Show every object")
                self.assertContains(page, "undone", times)

    def test_overridden_site_methods(self):
        class SingleSignOn(AdminSite):
            def login(self, request, extra_context=None):
                return HttpResponseRedirect("/sso/")

            def index(self, request, extra_context=None):
                return super().index(request, {"title": "Welcome back"})

            def each_context(self, request):
                return {**super().each_context(request), "site_header": "Their name"}

            def admin_view(self, view, cacheable=False):
                def inner(request, *args, **kwargs):
                    if "blocked" in request.GET:
                        raise PermissionDenied
                    return view(request, *args, **kwargs)

                return super().admin_view(inner, cacheable)

        self.mount((Category, admin.ModelAdmin), site_class=SingleSignOn)
        response = self.client.get("/admin/")
        self.assertContains(response, "Welcome back")
        self.assertContains(response, "Their name")
        self.assertEqual(
            self.client.get("/admin/shop/category/?blocked=1").status_code, 403
        )
        self.client.logout()
        self.assertRedirects(
            self.client.get("/admin/login/"), "/sso/", fetch_redirect_response=False
        )

    def test_addresses_of_the_project_under_ours(self):
        class Open(AdminSite):
            final_catch_all_view = False

        enquiry = path("admin/enquiry/", lambda request: HttpResponse("form"))
        self.mount((Category, admin.ModelAdmin), site_class=Open, extra=[enquiry])
        self.client.logout()
        self.assertContains(self.client.get("/admin/enquiry/"), "form")

    def test_a_page_of_the_project_called_search(self):
        class Site(AdminSite):
            def get_urls(self):
                page = path(
                    "mine/", lambda request: HttpResponse("mine"), name="search"
                )
                return [page, *super().get_urls()]

        self.mount((Category, admin.ModelAdmin), site_class=Site)
        self.assertContains(self.client.get("/admin/mine/"), "mine")
        page = self.client.get("/admin/")
        self.assertContains(page, 'data-br-palette-url-value="/admin/search/?"')

    def test_unknown_addresses(self):
        catch_all = path("<path:rest>", lambda request, rest: HttpResponse("other"))
        self.mount((Category, admin.ModelAdmin), extra=[catch_all])
        self.assertEqual(self.client.get("/admin/nonsense/").status_code, 404)
        response = self.client.get("/admin/shop/category?q=a")
        self.assertRedirects(response, "/admin/shop/category/?q=a", status_code=301)
        response = self.client.get(f"/admin/shop/category/{self.category.pk}/")
        self.assertRedirects(
            response, f"/admin/shop/category/{self.category.pk}/change/"
        )
        self.client.logout()
        self.assertEqual(self.client.get("/admin/nonsense/").status_code, 302)

    def test_djangos_admin_at_a_second_address(self):
        site = AdminSite()
        site.register(Category)
        urls = Urls(path("admin/", site_urls(site)), path("stock/", site.urls))
        with override_settings(ROOT_URLCONF=urls):
            for page in ("", "add/", f"{self.category.pk}/change/"):
                response = self.client.get(f"/stock/shop/category/{page}")
                self.assertEqual(response.status_code, 200)

    def test_view_site_link_with_a_prefix(self):
        response = self.client.get("/admin/", SCRIPT_NAME="/shop")
        self.assertEqual(response.status_code, 200)
        site = AdminSite()
        request = RequestFactory().get("/admin/", SCRIPT_NAME="/shop")
        request.user = self.superuser
        with override_settings(ROOT_URLCONF="tests.urls_replacing"):
            context = BackroomSite(site).context(request)
        self.assertEqual(context["site_url"], "/shop")


class ListTests(OverrideTestCase):
    @since(5, 1)
    def test_columns_like_djangos(self):
        class ProductList(admin.ModelAdmin):
            list_display = ["name", "supplier__country", "category", "tags_joined"]

            def tags_joined(self, obj):
                return "-"

        self.mount((Product, ProductList))
        response = self.client.get("/admin/shop/product/")
        self.assertContains(response, 'class="field-name br-row-name"')
        self.assertContains(response, 'class="column-tags_joined"')
        self.assertContains(response, 'id="result_list"')

    @since(5, 1)
    def test_related_choices_show_their_label(self):
        class LineList(admin.ModelAdmin):
            list_display = ["pk", "order__status"]

        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        OrderLine.objects.create(order=order, product=self.product, unit_price=1)
        self.mount((OrderLine, LineList))
        response = self.client.get("/admin/shop/orderline/")
        cell = response.context["list"].rows[0].cells[1]
        self.assertEqual(cell.value.content, order.get_status_display())

    def test_column_named_like_a_reverse_relation(self):
        class SupplierList(admin.ModelAdmin):
            list_display = ["name", "product"]

            def product(self, obj):
                return obj.product_set.count()

        self.mount((Supplier, SupplierList))
        response = self.client.get("/admin/shop/supplier/")
        headers = response.context["list"].headers
        self.assertTrue(headers[0].sort_url)
        self.assertIsNone(headers[1].sort_url)

    def test_filter_that_applies_by_default(self):
        class Current(admin.SimpleListFilter):
            title = "state"
            parameter_name = "state"

            def lookups(self, request, model_admin):
                return [("none", "Nothing"), ("all", "Everything")]

            def choices(self, changelist):
                for value, label in self.lookup_choices:
                    yield {
                        "selected": (self.value() or "none") == value,
                        "query_string": changelist.get_query_string({"state": value}),
                        "display": label,
                    }

            def queryset(self, request, queryset):
                return queryset if self.value() == "all" else queryset.none()

        class CategoryList(admin.ModelAdmin):
            list_filter = [Current]

        self.mount((Category, CategoryList))
        response = self.client.get("/admin/shop/category/")
        self.assertNotContains(response, "yet.")
        self.assertContains(response, "match this search")

    def test_filter_with_a_box_for_text(self):
        """Its template has the box, and nothing else about it says so."""

        class Named(admin.SimpleListFilter):
            title, parameter_name, template = "name", "named", "named.html"

            def lookups(self, request, model_admin):
                return [()]

            def choices(self, changelist):
                yield next(super().choices(changelist))

            def queryset(self, request, queryset):
                return queryset.filter(name=self.value()) if self.value() else queryset

        class Bare(Named):
            def choices(self, changelist):
                yield {"selected": self.value() is None, "query_parts": []}

        box = engines["django"].from_string('<input name="named">')
        for one in (Named, Bare):
            name = f"{one.__name__}List"
            self.mount(
                (Category, type(name, (admin.ModelAdmin,), {"list_filter": [one]}))
            )
            with self.subTest(one.__name__), mock.patch(
                "backroom.listing.get_template", return_value=box
            ):
                page = self.client.get("/admin/shop/category/")
                self.assertContains(page, '<input name="named">')
                (found,) = page.context["list"].filters
                self.assertFalse(found.is_active)
                page = self.client.get("/admin/shop/category/?named=Tea")
                (found,) = page.context["list"].filters
                self.assertTrue(found.is_active)
                self.assertEqual(found.summary, "Tea")

    def test_html_labels(self):
        class Labelled(admin.ModelAdmin):
            readonly_fields = ["state"]

            def state(self, obj):
                return "fine"

            state.short_description = format_html("<em>{}</em>", "state")

        self.mount((Category, Labelled))
        response = self.client.get(f"/admin/shop/category/{self.category.pk}/change/")
        self.assertContains(response, "<em>state</em>")


class InlinePermissionTests(OverrideTestCase):
    def test_someone_who_never_saw_one_of_the_inlines(self):
        class Lines(admin.TabularInline):
            model = OrderLine

        class Tags(admin.TabularInline):
            model = Product.tags.through

        class Few(admin.ModelAdmin):
            fields = ["name"]
            inlines = [Lines, Tags]

        self.mount((Product, Few))
        self.login_with("view_product", "change_product", "view_tag")
        url = f"/admin/shop/product/{self.product.pk}/change/"
        page = self.client.get(url)
        data = {"name": "Renamed", "_opened": page.context["opened"]}
        prefix = "Product_tags"
        data.update({f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0})
        self.assertContains(page, f'name="{prefix}-TOTAL_FORMS"')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Renamed")

    def test_a_row_there_can_only_be_one_of(self):
        """Django has a blank one, also for someone who may not add it."""

        class Lines(admin.TabularInline):
            model = OrderLine
            fields = ["quantity"]

            def get_formset(self, request, obj=None, **kwargs):
                formset = super().get_formset(request, obj, **kwargs)
                formset.max_num = formset.extra = 1
                return formset

        class Few(admin.ModelAdmin):
            fields = ["name"]
            inlines = [Lines]

        self.mount((Product, Few))
        self.login_with(
            "view_product", "change_product", "view_orderline", "change_orderline"
        )
        url = f"/admin/shop/product/{self.product.pk}/change/"
        page = self.client.get(url)
        prefix = re.search(r'name="([^"]+)-TOTAL_FORMS"', page.text)[1]
        self.assertNotContains(page, f'name="{prefix}-0-quantity"')
        data = {"name": "Renamed", "_opened": page.context["opened"]}
        for blank, status in [("1", 302), ("7", 422)]:
            # As a page of Django's has it, and with something typed there.
            sent = {f"{prefix}-TOTAL_FORMS": 1, f"{prefix}-INITIAL_FORMS": 0}
            sent[f"{prefix}-0-quantity"] = blank
            with self.subTest(blank):
                response = self.client.post(url, {**data, **sent})
                self.assertEqual(response.status_code, status)


class PatchedSiteTests(OverrideTestCase):
    """A package may put its own log-in on Django's class, for a second step."""

    data = {"username": "admin", "password": "pw", "next": "/admin/"}

    def setUp(self):
        super().setUp()
        self.superuser.set_password("pw")
        self.superuser.save()
        self.data = {**self.data, "username": self.superuser.username}
        self.client.logout()

    def log_in(self):
        response = self.client.post("/admin/login/", self.data)
        return response, "_auth_user_id" in self.client.session

    def test_a_replaced_login(self):
        def login(site, request, extra_context=None):
            return HttpResponseRedirect("/two-steps/")

        # Also when a decorator makes it look like Django's own.
        for method in (login, functools.wraps(AdminSite.login)(login)):
            with mock.patch.object(AdminSite, "login", method):
                self.mount((Category, admin.ModelAdmin))
                response, is_in = self.log_in()
            self.assertEqual(response["Location"], "/two-steps/")
            self.assertFalse(is_in)

    def test_a_login_on_the_site_itself(self):
        site = self.mount((Category, admin.ModelAdmin))
        site.login = lambda request, **kwargs: HttpResponseRedirect("/two-steps/")
        with override_settings(ROOT_URLCONF=Urls(path("admin/", site_urls(site)))):
            response, is_in = self.log_in()
        self.assertEqual(response["Location"], "/two-steps/")
        self.assertFalse(is_in)

    def test_logging_out_and_changing_a_password(self):
        for name, address in (
            ("logout", "logout/"),
            ("password_change", "password_change/"),
        ):
            self.client.force_login(self.superuser)
            with mock.patch.object(
                AdminSite, name, lambda *args: HttpResponse("theirs")
            ):
                self.mount((Category, admin.ModelAdmin))
                response = self.client.post(f"/admin/{address}")
            self.assertEqual(response.content, b"theirs")

    def test_otherwise_ours(self):
        for name in ("login", "logout", "password_change"):
            self.assertFalse(compat.is_patched(name), name)
        self.assertTrue(self.log_in()[1])


class CheckTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        gc.collect()  # Sites of other tests, which the checks would look at too.

    def test_replaced_templates(self):
        self.assertEqual(check_templates(None), [])
        with own_templates({"admin/change_list.html": "mine"}):
            (problem,) = check_templates(None)
        self.assertIn("templates: admin/change_list.html.", problem.msg)

    def test_replaced_templates_of_a_package(self):
        with mock.patch.object(
            compat, "app_of", return_value="grappelli"
        ), own_templates({"admin/change_list.html": "theirs"}):
            (problem,) = check_templates(None)
        self.assertIn("admin/change_list.html (from grappelli)", problem.msg)
        mine = own_templates({"admin/base.html": "", "admin/index.html": ""})
        origins = mock.patch.object(compat, "app_of", side_effect=["grappelli", None])
        with origins, mine:
            (problem,) = check_templates(None)
        self.assertIn(": admin/index.html, admin/base.html (from", problem.msg)

    def test_pages_left_to_django(self):
        with own_templates({"admin/shop/product/change_list.html": "mine"}):
            (problem,) = check_model_admins(None)
        self.assertEqual(problem.id, "backroom.W004")
        self.assertIn("admin/shop/product/change_list.html", problem.msg)

    def test_a_setting_of_a_base_class_does_not_hide_what_others_add(self):
        class Base(admin.ModelAdmin):
            change_form_template = "crm/form.html"
            django_pages = []

        class Fees(Base):
            change_list_template = "crm/fees.html"

        class Settled(Fees):
            django_pages = []

        with own_templates({"crm/form.html": "", "crm/fees.html": ""}):
            self.mount((Category, Fees), (Supplier, Settled), (Customer, Base))
            (problem,) = check_model_admins(None)
            self.assertEqual((problem.id, problem.obj), ("backroom.W004", Fees))
            self.assertIn("leaves out change_list_template, because", problem.msg)
            self.assertIn("inherited from Base", problem.msg)
            Fees.django_pages = ["list"]
            self.assertEqual(check_model_admins(None), [])

    def test_overridden_views_need_no_warning(self):
        self.assertEqual(check_model_admins(None), [])


class DjangoPageTests(OverrideTestCase):
    """What only Django's own page can show brings that page back."""

    BUTTON = (
        "{% extends 'admin/change_form.html' %}"
        "{% block object-tools-items %}Convert {{ lead }}{% endblock %}"
    )

    def urls(self):
        start = "/admin/shop/category/"
        return start, f"{start}{self.category.pk}/change/"

    def test_a_template_on_the_class(self):
        class Converted(admin.ModelAdmin):
            change_form_template = "crm/form.html"

            def change_view(self, request, object_id, form_url="", extra_context=None):
                extra = {"lead": "Anna", **(extra_context or {})}
                return super().change_view(request, object_id, form_url, extra)

        list_url, form_url = self.urls()
        with own_templates({"crm/form.html": self.BUTTON}):
            self.mount((Category, Converted))
            response = self.client.get(form_url)
            self.assertContains(response, "Convert Anna")
            self.assertTemplateUsed(response, "admin/change_form.html")
            data = {"name": "Renamed", "slug": "renamed"}
            self.assertRedirects(self.client.post(form_url, data), list_url)
            # The other pages are ours, and so is this one in a pop-up.
            self.assertOwnPage(self.client.get(list_url))
            self.assertOwnPage(self.client.get(f"{form_url}?_popup=1"))
            Converted.django_pages = []
            self.assertOwnPage(self.client.get(form_url))

    def test_a_form_left_to_django_is_so_in_a_popup(self):
        class Left(admin.ModelAdmin):
            django_pages = ["list", "form"]

        self.mount((Category, Left))
        list_url, form_url = self.urls()
        page = self.client.get(f"{form_url}?_popup=1")
        self.assertTemplateUsed(page, "admin/change_form.html")
        self.assertEqual(page["X-Frame-Options"], "SAMEORIGIN")
        data = {"name": "Renamed", "slug": "renamed", "_popup": "1"}
        saved = self.client.post(form_url, data)
        self.assertTemplateUsed(saved, "backroom/popup_response.html")
        self.assertOwnPage(self.client.get(f"{list_url}?_popup=1"))

    def test_a_template_for_one_model(self):
        self.mount((Category, admin.ModelAdmin), (Supplier, admin.ModelAdmin))
        list_url, form_url = self.urls()
        with own_templates({"admin/shop/category/submit_line.html": "<b>Send</b>"}):
            self.assertContains(self.client.get(form_url), "<b>Send</b>")
            self.assertOwnPage(self.client.get(list_url))
            self.assertOwnPage(self.client.get("/admin/shop/supplier/add/"))

    def test_a_dashboard_does_not_become_a_list(self):
        class Income(admin.ModelAdmin):
            change_list_template = "crm/income.html"

        with own_templates({"crm/income.html": "Income: {{ cl.result_count }}"}):
            self.mount((Category, Income))
            response = self.client.get(self.urls()[0])
        self.assertContains(response, "Income: 1")
        self.assertNotContains(response, self.category.name)

    def test_by_choice(self):
        class Plain(admin.ModelAdmin):
            django_pages = ["delete", "history"]

        self.mount((Category, Plain))
        list_url, form_url = self.urls()
        self.assertOwnPage(self.client.get(form_url))
        for page in ["delete", "history"]:
            response = self.client.get(f"{list_url}{self.category.pk}/{page}/")
            self.assertTemplateUsed(response, "admin/base.html")

    def test_a_login_page_of_the_project(self):
        class Site(AdminSite):
            login_template = "crm/login.html"

        with own_templates({"crm/login.html": "Welcome to the CRM"}):
            self.mount(site_class=Site)
            self.client.logout()
            response = self.client.get("/admin/", follow=True)
        self.assertContains(response, "Welcome to the CRM")

    def test_a_login_at_another_address(self):
        class Site(AdminSite):
            def get_urls(self):
                urls = [url for url in super().get_urls() if url.name != "login"]
                return [path("side-door/", self.login, name="login"), *urls]

        self.mount(site_class=Site)
        self.client.logout()
        response = self.client.get("/admin/login/")
        self.assertRedirects(response, "/admin/side-door/?next=/admin/login/")
        response = self.client.get("/admin/")
        self.assertRedirects(response, "/admin/side-door/?next=/admin/")


class SavingTests(OverrideTestCase):
    def test_writes_in_save_form_are_undone_after_an_error(self):
        class Lines(admin.TabularInline):
            model = Product
            fields = ["name", "unit_price"]
            extra = 0

        class Tree(admin.ModelAdmin):
            inlines = [Lines]

            def save_form(self, request, form, change):
                obj = super().save_form(request, form, change)
                obj.save()  # As django-treebeard does.
                return obj

        self.mount((Category, Tree))
        data = {
            "name": "Tea",
            "slug": "tea",
            "product_set-TOTAL_FORMS": 1,
            "product_set-INITIAL_FORMS": 0,
            "product_set-0-name": "Green",
            "product_set-0-unit_price": "a lot",
        }
        response = self.client.post("/admin/shop/category/add/", data)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(Category.objects.filter(name="Tea").exists())
        response = self.client.post(
            "/admin/shop/category/add/", {**data, "product_set-0-unit_price": "2"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Category.objects.filter(name="Tea").count(), 1)

    def test_a_row_deleted_meanwhile_whose_name_fails(self):
        class Lines(admin.TabularInline):
            model = OrderLine

        class OrderAdmin(admin.ModelAdmin):
            fields = ["customer"]
            inlines = [Lines]

        self.mount((Order, OrderAdmin))
        customer = Customer.objects.create(company="Bistro Lumen")
        order = Order.objects.create(customer=customer)
        data = {
            "customer": customer.pk,
            "lines-TOTAL_FORMS": 1,
            "lines-INITIAL_FORMS": 1,
            "lines-0-id": 999,
            "lines-0-order": order.pk,
            "lines-0-quantity": 2,
        }

        def fail(line):
            return line.product.name

        with mock.patch.object(OrderLine, "__str__", fail):
            url = f"/admin/shop/order/{order.pk}/change/"
            response = self.client.post(url, data)
        self.assertEqual(response.status_code, 422)

    def test_line_breaks_stay_as_they_are(self):
        self.mount((Category, admin.ModelAdmin))
        url = f"/admin/shop/category/{self.category.pk}/change/"
        for stored, sent, kept in [
            ("a\r\nb", "a\nb", "a\r\nb"),
            ("a\nb", "a\r\nb", "a\nb"),
            ("a\nb", "a\r\nb\r\nc", "a\nb\nc"),
            ("", "a\nb", "a\r\nb"),
        ]:
            Category.objects.filter(pk=self.category.pk).update(description=stored)
            data = {"name": "Tea", "slug": "tea", "description": sent}
            self.client.post(url, data)
            self.category.refresh_from_db()
            self.assertEqual(self.category.description, kept)

    def test_labels_that_are_html(self):
        class Lines(admin.TabularInline):
            model = Product
            fields = ["name"]
            verbose_name_plural = format_html("<i>{}</i> goods", "icon")
            extra = 1

        class CategoryAdmin(admin.ModelAdmin):
            inlines = [Lines]

        self.mount((Category, CategoryAdmin))
        url = f"/admin/shop/category/{self.category.pk}/change/"
        self.assertContains(self.client.get(url), "<h2><i>icon</i> goods</h2>")

    def test_scripts_not_written_for_turbo_get_a_page_load(self):
        class Scripted(admin.ModelAdmin):
            class Media:
                js = ["shop/form.js"]

        self.mount((Category, Scripted), (Supplier, admin.ModelAdmin))
        reload = 'name="turbo-visit-control" content="reload"'
        self.assertContains(self.client.get("/admin/shop/category/add/"), reload)
        self.assertNotContains(self.client.get("/admin/shop/supplier/add/"), reload)

    def test_messages_wait_for_the_page_that_is_shown(self):
        class Scripted(admin.ModelAdmin):
            class Media:
                js = ["shop/form.js"]

        class Plain(admin.ModelAdmin):
            django_pages = ["list"]

        self.mount(
            (Category, Scripted), (Supplier, Plain), (Customer, admin.ModelAdmin)
        )
        turbo = {"X-Turbo-Request-Id": "1"}
        data = dict.fromkeys(["name", "company", "slug", "country"], "tea")
        for name, is_loaded_twice in [
            ("category", True),
            ("supplier", True),
            ("customer", False),
        ]:
            url = f"/admin/shop/{name}/"
            self.client.post(f"{url}add/", data)
            first = self.client.get(url, headers=turbo).text
            self.assertIn("successfully", first)
            second = self.client.get(url).text
            self.assertEqual("successfully" in second, is_loaded_twice)

    def test_adding_a_user_without_the_password_choice(self):
        class Simple(UserAdmin):
            add_fieldsets = [(None, {"fields": ["username", "password1", "password2"]})]
            add_form = type("Form", (UserCreationForm,), {})

        self.mount((User, Simple))
        url = "/admin/auth/user/add/"
        page = self.client.get(url).text
        box = re.search(r'<div class="[^"]*" data-field="password1"[^>]*>', page)[0]
        self.assertNotIn(" hidden", box)
        password = "corr3ct horse"
        data = {"username": "ana", "password1": password, "password2": password}
        self.assertEqual(self.client.post(url, data).status_code, 302)

    def test_adding_a_user_with_a_wrong_password_choice(self):
        self.mount((User, UserAdmin))
        response = self.client.post(
            "/admin/auth/user/add/", {"username": "ana", "usable_password": "maybe"}
        )
        self.assertEqual(response.status_code, 422)


class SwitchingOverTests(OverrideTestCase):
    def test_a_typed_key_that_belongs_to_another_object(self):
        def edit_key(cls):
            return type("KeyAdmin", (cls,), {"object_actions": ["touch"]})

        class TagAdmin(admin.ModelAdmin):
            def touch(self, request, obj):
                pass

        class KeyForm(forms.ModelForm):
            def _post_clean(self):
                self.instance.pk = other.pk
                self.add_error(None, "Taken")

        first, other = (Category.objects.create(name=name) for name in "AB")
        cls = edit_key(TagAdmin)
        cls.form = KeyForm
        self.mount((Category, cls))
        response = self.client.post(f"/admin/shop/category/{first.pk}/change/", {})
        self.assertContains(response, "Taken", status_code=422)
        self.assertContains(response, f"/touch/{first.pk}/", status_code=422)
        self.assertNotContains(response, f"/touch/{other.pk}/", status_code=422)
        self.assertNotContains(response, f"/{other.pk}/history/", status_code=422)

    def test_engine_that_takes_our_templates(self):
        class Other:
            name = "other"

            def __init__(self, error=None):
                self.error = error

            def get_template(self, name):
                if self.error:
                    raise self.error

        ours = engines.all()
        skips = Other(TemplateDoesNotExist("backroom/base.html"))
        for first, expected in [
            (Other(), ["backroom.E010"]),
            (Other(ValueError("unknown tag 'load'")), ["backroom.E010"]),
            (skips, []),
        ]:
            with mock.patch.object(engines, "all", return_value=[first, *ours]):
                found = check_engines(None)
            self.assertEqual([p.id for p in found], expected)
        self.assertEqual(check_engines(None), [])

    def test_a_theme_does_not_hide_the_projects_templates(self):
        own = "admin/change_form.html"
        names = [own, *(f"admin/theme{number}.html" for number in range(6))]
        origin = SimpleNamespace(origin=SimpleNamespace(name=""))

        def template(name):
            origin.origin.name = name
            return origin

        with mock.patch.multiple(
            compat,
            replaced_templates=lambda _names: names,
            get_template=template,
            app_of=lambda path: None if path == own else "theme",
        ):
            self.assertEqual(compat.ignored_templates([]), [own, "6 from theme"])

    def test_site_templates_are_listed(self):
        class Site(AdminSite):
            index_template = "mine.html"

        site = self.mount(site_class=Site)
        found = [p for p in check_model_admins(None) if p.obj is type(site)]
        self.assertEqual([p.id for p in found], ["backroom.W004"])

    """What developers missed who made Backroom their only admin."""

    def test_additions_to_the_head_are_on_every_page(self):
        self.mount((Category, admin.ModelAdmin), (User, UserAdmin))
        base = (
            '{% extends "backroom/base.html" %}'
            '{% block head %}{{ block.super }}<meta name="mine">{% endblock %}'
        )
        # Below the project's folder, so that "extends" finds ours.
        with own_templates({"backroom/base.html": base}):
            for path_ in [
                "shop/category/",
                "shop/category/add/",
                f"shop/category/{self.category.pk}/delete/",
                f"auth/user/{self.superuser.pk}/password/",
            ]:
                response = self.client.get(f"/admin/{path_}")
                self.assertContains(response, '<meta name="mine">')

    def test_nonce(self):
        (templates,) = settings.TEMPLATES
        options = templates["OPTIONS"]
        processors = [
            *options["context_processors"],
            "tests.test_overrides.unused_nonce",
        ]
        options = {**options, "context_processors": processors}
        self.mount((Category, admin.ModelAdmin))
        self.assertNotContains(self.client.get("/admin/shop/category/"), "csp-nonce")
        with override_settings(TEMPLATES=[{**templates, "OPTIONS": options}]):
            self.assertContains(
                self.client.get("/admin/shop/category/"),
                '<meta name="csp-nonce" content="abc">',
            )

    def test_logo_and_styles_from_elsewhere(self):
        self.mount()
        with override_settings(
            BACKROOM={
                "LOGO": "https://example.com/l.png",
                "STYLES": ["shop/a.css", "/b.css"],
            }
        ):
            page = self.client.get("/admin/").text
        self.assertIn('src="https://example.com/l.png"', page)
        self.assertIn('href="/static/shop/a.css"', page)
        self.assertIn('href="/b.css"', page)

    def test_hidden_count(self):
        class Uncounted(admin.ModelAdmin):
            show_result_count = False
            list_per_page = 1

        Category.objects.create(name="Bakery", slug="bakery")
        self.mount((Category, Uncounted))
        page = self.client.get("/admin/shop/category/").text
        self.assertNotIn("2 categories", page)
        self.assertNotIn("Select all 2", page)
        self.assertIn("Select all", page)

    def test_link_to_a_read_only_relation(self):
        class Locked(admin.ModelAdmin):
            fields = readonly_fields = ["name", "category", "supplier"]

        self.mount((Product, Locked), (Category, admin.ModelAdmin))
        url = f"/admin/shop/product/{self.product.pk}/change/"
        link = f'<a href="/admin/shop/category/{self.category.pk}/change/">Drinks</a>'
        self.assertContains(self.client.get(url), link, html=True)
        # The supplier isn't registered here.
        self.assertNotContains(self.client.get(url), "/admin/shop/supplier/")
        # A pop-up has no room for another page.
        self.assertNotContains(self.client.get(f"{url}?_popup=1"), link, html=True)
        self.login_with("view_product")
        self.assertNotContains(self.client.get(url), link, html=True)

    def test_yes_and_no_from_a_property(self):
        def is_tea(product):
            return product.name.endswith("tea")

        is_tea.boolean = True

        class Listed(admin.ModelAdmin):
            list_display = ["name", "is_tea", "available_from"]

        with mock.patch.object(Product, "is_tea", property(is_tea), create=True):
            self.mount((Product, Listed))
            response = self.client.get("/admin/shop/product/")
        self.assertContains(response, "br-bool-yes")
        self.assertContains(response, 'class="field-available_from whitespace-nowrap"')

    def test_order_of_rows_without_a_place(self):
        class Lines(admin.TabularInline):
            model = Product
            fields = ["name", "units_in_stock"]
            ordering_field = "units_in_stock"

        class Sorted(admin.ModelAdmin):
            inlines = [Lines]

        Product.objects.update(units_in_stock=0)
        Product.objects.create(
            name="Apple tea", category=self.category, unit_price=1, units_in_stock=0
        )
        self.mount((Category, Sorted))
        with mock.patch.object(Product._meta, "ordering", ["name"]):
            page = self.client.get(
                f"/admin/shop/category/{self.category.pk}/change/"
            ).text
        self.assertLess(page.index("Apple tea"), page.index("Mountain tea"))

    @since(5, 1)
    def test_password_page(self):
        self.mount((User, UserAdmin))
        response = self.client.get(f"/admin/auth/user/{self.superuser.pk}/password/")
        self.assertContains(response, '<a href="../change/">root</a>', html=True)
        self.assertContains(response, "Disable password-based authentication")
        response = self.client.get("/admin/auth/user/add/")
        self.assertContains(response, "you’ll be able to edit more user options")

    def test_template_for_a_part_of_one_models_list(self):
        class Plain(admin.ModelAdmin):
            pass

        with own_templates({"admin/shop/category/pagination.html": "mine"}):
            self.mount((Category, Plain))
            page = self.client.get("/admin/shop/category/").text
            self.assertNotIn("backroom/app.css", page)
            self.assertIn("mine", page)

    def test_forgotten_app(self):
        apps = [name for name in settings.INSTALLED_APPS if name != "backroom"]
        with override_settings(INSTALLED_APPS=apps), self.assertRaisesMessage(
            ImproperlyConfigured, "INSTALLED_APPS"
        ):
            site_urls(AdminSite())


class UnusedNonce:
    """Django's nonce is false until something has printed it."""

    def __bool__(self):
        return False

    def __str__(self):
        return "abc"


def unused_nonce(request):
    return {"csp_nonce": UnusedNonce()}
