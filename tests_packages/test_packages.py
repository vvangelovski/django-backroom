"""Pages of other packages. Run with ``tox -e packages``."""

import re
from copy import deepcopy
from importlib import import_module
from importlib.metadata import version as version_of
from types import SimpleNamespace
from unittest import mock, skipIf, skipUnless

import django
from constance import config
from constance.admin import ConstanceForm
from django import forms
from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import Group, Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import URLPattern, get_resolver
from django.utils.datastructures import MultiValueDict
from django_better_admin_arrayfield.admin.mixins import DynamicArrayMixin
from django_better_admin_arrayfield.forms.fields import DynamicArrayField
from django_otp.oath import totp
from django_otp.plugins.otp_email.models import EmailDevice
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice
from djmoney.money import Money
from guardian.shortcuts import assign_perm, get_perms
from library.admin import ArticleAdmin, BookAdmin, FolderAdmin, ParcelAdmin
from library.models import (
    Article,
    Book,
    Branch,
    Comment,
    Everything,
    Folder,
    Invoice,
    Leaflet,
    Opening,
    Parcel,
    Record,
    Shelf,
    Topic,
    Track,
)
from reversion.models import Version
from waffle.models import Flag, Switch

from backroom import compat
from backroom.conf import check_model_admins
from backroom.widgets import replace_widgets
from tests.e2e.browser import BrowserTestCase

INSTALLED = {
    name: tuple(int(part) for part in version_of(name).split(".")[:2])
    for name in ["django-constance", "django-import-export", "django-simple-history"]
}
# Older versions of Django get older versions of the packages, which do less.
import_export_4 = INSTALLED["django-import-export"] >= (4, 0)
constance_history = INSTALLED["django-constance"] >= (4, 4)
history_changes = INSTALLED["django-simple-history"] >= (3, 7)
history_to_look_at = INSTALLED["django-simple-history"] >= (3, 6)
FORMAT = "format" if import_export_4 else "input_format"
CRONTAB = ("django_celery_beat", "CrontabSchedule")
FORMAT_OUT = "format" if import_export_4 else "file_format"


class PackageTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("root", password="pw")

    def setUp(self):
        self.client.force_login(self.user)

    def assertOurs(self, response, status=200):
        self.assertEqual(response.status_code, status)
        names = [t.name for t in response.templates if t.name]
        self.assertEqual([n for n in names if not is_ours(n)], [])
        self.assertIn('class="br-sidebar"', response.text)
        self.assertNotIn("/static/admin/", response.text)
        self.assertNotIn("jquery", response.text)

    def login_with(self, *codenames):
        user = User.objects.create_user("limited", password="pw", is_staff=True)
        user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
        self.client.force_login(user)


def is_ours(name):
    return name.startswith(("backroom/", "django/forms/"))


class RangeFilterTests(PackageTestCase):
    def test_filters(self):
        Book.objects.create(name="Old", price=5, published="2020-01-02")
        Book.objects.create(name="New", price=9, published="2026-01-02")
        page = self.client.get("/admin/library/book/")
        self.assertOurs(page)
        self.assertContains(page, "From date")
        self.assertContains(page, 'name="created__range__gte_1"')
        for query in [
            {"published__range__gte": "2025-01-01"},
            {"price__range__gte": "6", "price__range__lte": "10"},
        ]:
            page = self.client.get("/admin/library/book/", query)
            self.assertContains(page, "br-filter-active")
            self.assertContains(page, "Select New")
            self.assertNotContains(page, "Select Old")
        page = self.client.get("/admin/library/book/", {"price__range__gte": "x"})
        self.assertContains(page, "Enter a number")


class CheckTests(TestCase):
    def test_warns_only_about_the_lists_we_leave_to_the_package(self):
        problems = check_model_admins(None)
        self.assertEqual({p.id for p in problems}, {"backroom.W004"})
        self.assertEqual(
            {p.obj.__name__ for p in problems},
            {"TrackAdmin", "ShelfAdmin", "TopicAdmin"},
        )
        self.assertTrue(all("The list page" in p.msg for p in problems))


class ImportExportTests(PackageTestCase):
    url = "/admin/library/book/"

    def test_links_above_the_list(self):
        Book.objects.create(name="Emma")
        response = self.client.get(f"{self.url}?q=&published__isnull=True")
        self.assertOurs(response)
        self.assertContains(response, f'href="{self.url}import/"')
        self.assertContains(response, f'href="{self.url}export/?q=&amp;published')
        with mock.patch.object(BookAdmin, "has_import_permission", return_value=False):
            self.assertNotContains(self.client.get(self.url), "import/")

    def test_import(self):
        Book.objects.create(pk=1, name="Emma", price=5)
        page = self.client.get(f"{self.url}import/")
        self.assertOurs(page)
        text = "id,name,price,published\n1,Emma,6,\n,Persuasion,7,2026-01-31\n"
        response = self.client.post(
            f"{self.url}import/",
            {
                "resource": "0",
                FORMAT: "0",
                "import_file": SimpleUploadedFile("books.csv", text.encode()),
            },
        )
        self.assertOurs(response)
        self.assertContains(response, "Persuasion")
        self.assertEqual(Book.objects.count(), 1)
        form = response.context["confirm_form"]
        response = self.client.post(f"{self.url}process_import/", form.initial)
        self.assertRedirects(response, self.url)
        self.assertEqual(Book.objects.get(pk=1).price, 6)
        self.assertTrue(Book.objects.filter(name="Persuasion").exists())

    def test_import_with_mistakes(self):
        def send(text, **data):
            file = SimpleUploadedFile("books.csv", text.encode())
            return self.client.post(
                f"{self.url}import/",
                {"resource": "0", FORMAT: "0", "import_file": file, **data},
            )

        response = send("id,name,price,published\n1,Emma,cheap,\n")
        self.assertOurs(response)
        self.assertContains(response, "Nothing was stored")
        self.assertFalse(Book.objects.exists())
        self.assertOurs(send("id,name\n", **{FORMAT: ""}))

    def test_export(self):
        Book.objects.create(name="Emma")
        page = self.client.get(f"{self.url}export/")
        self.assertOurs(page)
        data = {"resource": "0", FORMAT_OUT: "0", "bookresource_name": "on"}
        response = self.client.post(f"{self.url}export/", data)
        if import_export_4:
            # Columns of the other kind of file show once it's chosen.
            self.assertContains(page, '{"resource": ["1"]}')
            self.assertEqual(response.content.decode().split(), ["name", "Emma"])
        else:
            self.assertIn(",Emma,", response.content.decode())

    @skipIf(import_export_4, "Asks on a page of its own since")
    def test_export_from_the_list(self):
        books = [Book.objects.create(name=name) for name in ("Emma", "Persuasion")]
        self.assertContains(self.client.get(self.url), 'name="file_format"')
        data = {"action": "export_admin_action", "_selected_action": books[0].pk}
        response = self.client.post(self.url, {**data, "file_format": "0"})
        self.assertIn(",Emma,", response.content.decode())
        self.assertNotIn("Persuasion", response.content.decode())
        response = self.client.post(self.url, data, follow=True)
        self.assertOurs(response)
        self.assertContains(response, "You must select an export format")

    @skipUnless(import_export_4, "Exports at once before")
    def test_export_from_the_list_and_the_form(self):
        books = [Book.objects.create(name=name) for name in ("Emma", "Persuasion")]
        for url, data in [
            (
                self.url,
                {"action": "export_admin_action", "_selected_action": books[0].pk},
            ),
            (
                f"{self.url}{books[0].pk}/change/",
                {"name": "Emma", "price": "0", "_export-item": "1"},
            ),
        ]:
            response = self.client.post(url, data)
            self.assertOurs(response)
            self.assertContains(response, f'action="{self.url}export/"')
            form = response.context["form"]
            self.assertEqual(form.initial["export_items"], [books[0].pk])
        self.assertContains(
            self.client.get(f"{self.url}{books[0].pk}/change/"), "_export-item"
        )


class SimpleHistoryTests(PackageTestCase):
    def setUp(self):
        super().setUp()
        self.record = Record.objects.create(name="First", price=1)
        self.record.name = "Second"
        self.record.price = 2
        self.record.save()
        self.url = f"/admin/library/record/{self.record.pk}/"

    def test_history(self):
        response = self.client.get(f"{self.url}history/")
        self.assertOurs(response)
        self.assertContains(response, f"history/{self.record.history.last().pk}/")
        if history_changes:
            self.assertContains(response, "<del>First</del>")
        self.assertContains(self.client.get(f"{self.url}change/"), "history/")

    def test_look_at_a_version_and_bring_it_back(self):
        version = self.record.history.last()
        url = f"{self.url}history/{version.pk}/"
        response = self.client.get(url)
        self.assertOurs(response)
        self.assertContains(response, 'value="First"')
        self.assertContains(response, "Revert")
        # A comma, which only our own box accepts.
        data = {"name": "First", "price": "1,50", "published": "2026-01-31"}
        self.assertOurs(self.client.post(url, {**data, "name": ""}))
        response = self.client.post(url, {**data, "_save": "1"})
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual((self.record.name, str(self.record.price)), ("First", "1.50"))

    @skipUnless(history_to_look_at, "Who may only look can't see the history before")
    def test_only_look(self):
        self.login_with("view_record")
        version = self.record.history.last()
        response = self.client.get(f"{self.url}history/{version.pk}/")
        self.assertOurs(response)
        self.assertNotContains(response, 'name="_save"')


class ReversionTests(PackageTestCase):
    url = "/admin/library/article/"

    def setUp(self):
        super().setUp()
        data = {
            "name": "First",
            "price": "1",
            "comment_set-TOTAL_FORMS": 1,
            "comment_set-INITIAL_FORMS": 0,
            "comment_set-0-text": "Good",
        }
        self.client.post(f"{self.url}add/", data)
        self.article = Article.objects.get()
        comment = Comment.objects.get()
        self.data = {
            **data,
            "name": "Second",
            "comment_set-INITIAL_FORMS": 1,
            "comment_set-0-id": comment.pk,
            "comment_set-0-article": self.article.pk,
            "comment_set-0-text": "Bad",
        }
        self.client.post(f"{self.url}{self.article.pk}/change/", self.data)

    def versions(self):
        return Version.objects.get_for_object(self.article).order_by("pk")

    def test_history(self):
        self.assertEqual(self.versions().count(), 2)
        response = self.client.get(f"{self.url}{self.article.pk}/history/")
        self.assertOurs(response)
        for version in self.versions():
            self.assertContains(response, f"/history/{version.pk}/")

    def test_look_at_a_version_and_bring_it_back(self):
        first = self.versions().first()
        url = f"{self.url}{self.article.pk}/history/{first.pk}/"
        response = self.client.get(url)
        self.assertOurs(response)
        self.assertContains(response, 'value="First"')
        self.assertContains(response, 'value="Good"')
        self.assertNotContains(response, "_addanother")
        self.article.refresh_from_db()
        self.assertEqual(self.article.name, "Second")
        # A mistake comes back as a page, not as "Could not load".
        response = self.client.post(url, {**self.data, "name": ""})
        self.assertOurs(response)
        self.assertContains(response, "This field is required")
        response = self.client.post(
            url, {**self.data, "name": "First", "comment_set-0-text": "Good"}
        )
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.name, "First")
        self.assertEqual(Comment.objects.get().text, "Good")

    def test_recover(self):
        self.assertContains(self.client.get(self.url), f"{self.url}recover/")
        self.article.delete()
        response = self.client.get(f"{self.url}recover/")
        self.assertOurs(response)
        address = re.search(r'href="([^"]*/recover/\d+/)"', response.text)[1]
        response = self.client.get(address)
        self.assertOurs(response)
        self.assertFalse(Article.objects.exists())
        response = self.client.post(
            address, self.data, headers={"X-Backroom-Form": "1"}
        )
        self.assertIn("X-Backroom-Location", response)
        self.assertEqual(Article.objects.get().name, "Second")

    def test_a_list_of_the_projects_own_has_no_link_to_recover(self):
        own = {
            "import_export_change_list_template": "own.html",
            "django_pages": [],
        }
        with mock.patch.multiple(ArticleAdmin, create=True, **own):
            page = self.client.get(self.url)
        self.assertOurs(page)
        self.assertNotContains(page, "recover/")

    def test_actions_are_recorded(self):
        url = f"{self.url}row-action/make_free/{self.article.pk}/"
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(self.versions().count(), 3)

    def test_a_template_of_the_projects_own_wins(self):
        with mock.patch.object(
            ArticleAdmin, "object_history_template", "admin/object_history.html"
        ):
            self.assertIn(ArticleAdmin, [p.obj for p in check_model_admins(None)])


class GuardianTests(PackageTestCase):
    def test_permissions(self):
        folder = Folder.objects.create(name="Plans")
        reader = User.objects.create_user("reader")
        group = Group.objects.create(name="Staff")
        assign_perm("view_folder", group, folder)
        url = f"/admin/library/folder/{folder.pk}/"
        self.assertContains(self.client.get(f"{url}change/"), f"{url}permissions/")
        response = self.client.get(f"{url}permissions/")
        self.assertOurs(response)
        self.assertContains(response, "Can view folder")
        response = self.client.post(
            f"{url}permissions/", {"user": "nobody", "submit_manage_user": "1"}
        )
        self.assertOurs(response)
        response = self.client.post(
            f"{url}permissions/", {"user": "reader", "submit_manage_user": "1"}
        )
        self.assertEqual(response.status_code, 302)
        page = self.client.get(response.url)
        self.assertOurs(page)
        self.assertContains(page, 'data-controller="br-picker"')
        self.client.post(response.url, {"permissions": ["change_folder"]})
        self.assertEqual(get_perms(reader, folder), ["change_folder"])
        address = f"{url}permissions/group-manage/{group.pk}/"
        self.assertOurs(self.client.get(address))
        # Then the package names other templates, whose scripts don't know our boxes.
        with_grappelli = SimpleNamespace(INSTALLED_APPS=["grappelli"])
        with mock.patch("guardian.admin.settings", with_grappelli):
            for page in (response.url, address, f"{url}permissions/"):
                self.assertOurs(self.client.get(page))

    def test_link_without_the_addresses(self):
        folder = Folder.objects.create(name="Plans")
        with mock.patch.object(FolderAdmin, "include_object_permissions_urls", False):
            response = self.client.get(f"/admin/library/folder/{folder.pk}/change/")
        self.assertNotContains(response, "permissions/")


class TogetherTests(PackageTestCase):
    def test_three_at_once(self):
        thing = Everything.objects.create(name="Thing")
        url = f"/admin/library/everything/{thing.pk}/"
        response = self.client.get("/admin/library/everything/")
        self.assertOurs(response)
        self.assertContains(response, "import/")
        response = self.client.get(f"{url}change/")
        self.assertOurs(response)
        self.assertContains(response, "permissions/")
        for page in ("history", "permissions"):
            self.assertOurs(self.client.get(f"{url}{page}/"))

    def test_djangos_admin_is_left_alone(self):
        Book.objects.create(name="Emma")
        response = self.client.get("/django-admin/library/book/import/")
        self.assertContains(response, "/static/admin/")
        self.assertEqual(admin.site._registry[Book].import_template_name[:5], "admin")


class TreeAndSortingTests(PackageTestCase):
    def test_lists_stay_with_the_package(self):
        record = Record.objects.create(name="Record")
        Track.objects.create(record=record, title="One", place=1)
        Shelf.objects.create(name="Shelf", parent=Shelf.objects.create(name="Room"))
        Topic.add_root(name="Topic")
        for name, script in [
            ("track", "adminsortable2/js"),
            ("shelf", "mptt/draggable-admin.js"),
            ("topic", "treebeard/"),
        ]:
            response = self.client.get(f"/admin/library/{name}/")
            self.assertContains(response, script)
            self.assertContains(response, "/static/admin/")
            self.assertOurs(self.client.get(f"/admin/library/{name}/add/"))

    def test_a_stale_form_leaves_a_moved_node_alone(self):
        first = Topic.add_root(name="First")
        Topic.add_root(name="Second")
        node = Topic.add_root(name="Node")
        url = f"/admin/library/topic/{node.pk}/change/"
        form = self.client.get(url).context_data["form"]
        data = {f.html_name: f.field.prepare_value(f.initial) or "" for f in form}
        data["_opened"] = self.client.get(url).context_data["opened"]
        Topic.objects.get(pk=node.pk).move(
            Topic.objects.get(pk=first.pk), "first-child"
        )
        self.client.post(url, {**data, "name": "Renamed"})
        node = Topic.objects.get(pk=node.pk)
        self.assertEqual((node.name, node.get_parent()), ("Renamed", first))
        # Moving it on purpose still works.
        ref = next(name for name in data if name.endswith(("ref_node", "ref_node_id")))
        self.client.post(url, {**data, "name": "Renamed", ref: first.pk})
        names = [topic.name for topic in Topic.get_root_nodes()]
        self.assertEqual(names, ["First", "Renamed", "Second"])

    def test_sortable_inline(self):
        record = Record.objects.create(name="Record")
        tracks = [
            Track.objects.create(record=record, title=title, place=place)
            for title, place in [("Two", 2), ("One", 1)]
        ]
        url = f"/admin/library/record/{record.pk}/change/"
        response = self.client.get(url)
        self.assertOurs(response)
        self.assertNotContains(response, "adminsortable2/")
        self.assertLess(
            response.text.index('value="One"'), response.text.index('value="Two"')
        )
        data = {
            "name": "Record",
            "price": "0",
            "track_set-TOTAL_FORMS": 3,
            "track_set-INITIAL_FORMS": 2,
        }
        rows = [(tracks[0], "Two", 1), (tracks[1], "One", 2), (None, "Three", 3)]
        # The rows' numbers in the form are those of the page before.
        for number, (track, title, place) in zip([1, 0, 2], rows):
            prefix = f"track_set-{number}"
            data[f"{prefix}-id"] = track.pk if track else ""
            data[f"{prefix}-record"] = record.pk
            data[f"{prefix}-title"] = title
            data[f"{prefix}-place"] = place
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(
            list(record.track_set.values_list("title", flat=True)),
            ["Two", "One", "Three"],
        )


class ConstanceTests(PackageTestCase):
    url = "/admin/constance/config/"
    values = {
        "SHOP_NAME": "Harbour",
        "GREETING": "hi",
        "OPEN": "on",
        "MOST_ITEMS": "20",
        "CLOSED_FROM": "2026-12-24",
        "BACK_AT_0": "2027-01-04",
        "BACK_AT_1": "08:30",
    }

    def values_with(self, **changed):
        page = self.client.get(self.url)
        version = page.context["form"].initial["version"]
        return {**self.values, "version": version, **changed}

    def test_settings(self):
        page = self.client.get(self.url)
        self.assertOurs(page)
        self.assertContains(page, "<summary>Holidays</summary>")
        self.assertContains(page, 'type="date" name="CLOSED_FROM"')
        self.assertContains(page, "Default: Harbour")

    def test_save_and_history(self):
        if constance_history:
            self.assertOurs(self.client.get(f"{self.url}history/"))
        response = self.client.post(self.url, self.values_with(SHOP_NAME="Quay"))
        self.assertRedirects(response, self.url)
        self.assertEqual(config.SHOP_NAME, "Quay")
        page = self.client.get(self.url)
        self.assertEqual(f'href="{self.url}history/"' in page.text, constance_history)
        if constance_history:
            page = self.client.get(f"{self.url}history/")
            self.assertOurs(page)
            self.assertContains(page, "SHOP_NAME")
            # The log leads to an address that the package sends on to the form.
            log = self.client.get(f"{self.url}Config/change/")
            self.assertRedirects(log, self.url)

    def test_mistakes(self):
        response = self.client.post(self.url, self.values_with(BACK_AT_0="soon"))
        self.assertOurs(response, 422)
        self.assertContains(response, "Enter a valid date", status_code=422)
        # The mistake isn't hidden in a closed group.
        self.assertContains(response, 'br-collapse" open', status_code=422)

    def test_who_may_only_look(self):
        # Before version 4, the package then keeps the settings locked for everyone.
        fields = import_module(ConstanceForm.__module__).FIELDS
        self.addCleanup(fields.update, deepcopy(dict(fields)))
        self.login_with("view_config")
        page = self.client.get(self.url)
        self.assertOurs(page)
        self.assertNotContains(page, "Reset to default")
        self.assertNotContains(page, ">Save<")


class HijackTests(PackageTestCase):
    def test_button(self):
        ann = User.objects.create_user("ann", password="pw", is_staff=True)
        page = self.client.get("/admin/auth/user/")
        self.assertNotContains(page, "hijack.js")
        self.assertOurs(page)
        self.assertContains(page, "/hijack/acquire/?next=%2Fadmin%2F")
        self.client.post("/hijack/acquire/?next=/admin/", {"user_pk": ann.pk})
        self.assertContains(self.client.get("/admin/"), "on behalf of")


@override_settings(ROOT_URLCONF="urls_impersonate")
class ImpersonateTests(PackageTestCase):
    def setUp(self):
        super().setUp()
        self.ann = User.objects.create_user("ann", password="pw", is_staff=True)
        self.url = f"/impersonate/{self.ann.pk}/"

    def test_column(self):
        page = self.client.get("/admin/auth/user/")
        self.assertOurs(page)
        self.assertContains(page, "Impersonate User")
        self.assertContains(page, f'<a href="{self.url}" target=')
        self.assertContains(page, "br-html")
        # Only for those who may, which the package decides.
        self.login_with("view_user")
        page = self.client.get("/admin/auth/user/")
        self.assertOurs(page)
        self.assertNotContains(page, "Impersonate")

    def test_the_admin_stays_with_the_real_user(self):
        self.client.get(self.url)
        self.assertContains(self.client.get("/"), "Hello ann")
        page = self.client.get("/admin/")
        self.assertOurs(page)
        self.assertEqual(page.wsgi_request.user.username, "root")
        self.client.get("/impersonate/stop/")
        self.assertContains(self.client.get("/"), "Hello root")

    def test_as_someone_else_in_the_admin(self):
        everywhere = {"REQUIRE_SUPERUSER": True, "URI_EXCLUSIONS": ()}
        with override_settings(IMPERSONATE=everywhere):
            self.ann.user_permissions.set(
                Permission.objects.filter(codename="view_user")
            )
            self.client.get(self.url)
            page = self.client.get("/admin/auth/user/")
            self.assertOurs(page)
            self.assertEqual(page.wsgi_request.user.username, "ann")
            self.assertNotContains(page, "Add user")
            url = f"/admin/auth/user/{self.ann.pk}/change/"
            self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_log(self):
        self.client.get(self.url)
        url = "/admin/impersonate/impersonationlog/"
        for query in ("", "?session=incomplete", f"?impersonator={self.user.pk}"):
            page = self.client.get(url + query)
            self.assertOurs(page)
            self.assertContains(page, 'class="field-_impersonating')
        page = self.client.get(url + "?session=complete")
        self.assertNotContains(page, 'class="field-_impersonating')
        entry = page.context_data["list"].changelist.model.objects.get()
        self.assertOurs(self.client.get(f"{url}{entry.pk}/change/"))


class MoneyTests(PackageTestCase):
    def setUp(self):
        super().setUp()
        self.invoice = Invoice.objects.create(number="A1", total=Money("12.5", "EUR"))

    def test_list(self):
        page = self.client.get("/admin/library/invoice/")
        self.assertOurs(page)
        self.assertContains(page, "€12.50")
        self.assertContains(page, 'class="field-total br-amount br-short"')
        self.assertContains(page, 'role="group" aria-label="Paid: A1"')
        page = self.client.get("/admin/library/invoice/?total_currency=USD")
        self.assertNotContains(page, "€12.50")

    def test_form(self):
        url = f"/admin/library/invoice/{self.invoice.pk}/change/"
        page = self.client.get(url)
        self.assertOurs(page)
        self.assertContains(page, 'aria-label="Currency"')
        data = {
            "number": "A1",
            "total_0": "1250,75",
            "total_1": "USD",
            "paid_0": "",
            "paid_1": "EUR",
            "invoiceline_set-TOTAL_FORMS": "1",
            "invoiceline_set-INITIAL_FORMS": "0",
            "invoiceline_set-0-price_0": "3",
            "invoiceline_set-0-price_1": "EUR",
        }
        self.assertRedirects(self.client.post(url, data), "/admin/library/invoice/")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, Money("1250.75", "USD"))
        self.assertIsNone(self.invoice.paid)
        self.assertEqual(self.invoice.invoiceline_set.get().price, Money(3, "EUR"))
        history = self.client.get(f"/admin/library/invoice/{self.invoice.pk}/history/")
        self.assertContains(history, "$1,250.75")
        page = self.client.post(url, {**data, "total_0": "much"})
        self.assertOurs(page, 422)
        self.assertContains(page, 'value="much"', status_code=422)


@skipUnless(apps.is_installed("django_celery_beat"), "Not for this version of Django")
class CeleryBeatTests(PackageTestCase):
    url = "/admin/django_celery_beat/"

    def setUp(self):
        super().setUp()
        model = apps.get_model(*CRONTAB)
        self.crontab = model.objects.create(minute="0", hour="4")
        self.tasks = apps.get_model("django_celery_beat", "PeriodicTask").objects

    def test_every_page(self):
        for name in [
            "periodictask",
            "crontabschedule",
            "intervalschedule",
            "clockedschedule",
            "solarschedule",
        ]:
            with self.subTest(name):
                self.assertOurs(self.client.get(f"{self.url}{name}/"))
                self.assertOurs(self.client.get(f"{self.url}{name}/add/"))

    def test_task(self):
        page = self.client.get(f"{self.url}periodictask/add/")
        is_new = hasattr(self.crontab, "human_readable")
        if is_new:
            self.assertContains(page, "At 04:00 AM UTC (0 4 * * *)")
        else:
            self.assertContains(page, "0 4 * * *")
        self.assertNotContains(page, "crontab_translation")
        data = {
            "name": "Night",
            "task": "shop.tasks.tidy",
            "crontab": self.crontab.pk,
            "enabled": "on",
            "args": "[]",
            "kwargs": "{}",
            "headers": "{}",
        }
        page = self.client.post(
            f"{self.url}periodictask/add/", {**data, "args": "nonsense"}
        )
        self.assertOurs(page, 422)
        self.assertContains(page, "Unable to parse JSON", status_code=422)
        response = self.client.post(f"{self.url}periodictask/add/", data)
        self.assertRedirects(response, f"{self.url}periodictask/")
        task = self.tasks.get(name="Night")
        self.assertEqual(task.task, "shop.tasks.tidy")
        self.assertOurs(self.client.get(f"{self.url}periodictask/{task.pk}/change/"))
        page = self.client.get(f"{self.url}crontabschedule/{self.crontab.pk}/change/")
        self.assertOurs(page)
        if is_new:
            # The schedule lists the tasks that use it.
            self.assertContains(page, "Night")
        self.client.post(
            f"{self.url}periodictask/",
            {"action": "disable_tasks", "_selected_action": task.pk, "index": "0"},
        )
        task.refresh_from_db()
        self.assertFalse(task.enabled)

    def test_registered_tasks_can_be_chosen(self):
        from celery import current_app

        def count():
            pass

        name = "shop.tasks.count"
        current_app.task(name=name)(count)
        self.addCleanup(current_app.tasks.unregister, name)
        form = apps.get_app_config("django_celery_beat").module.admin.PeriodicTaskForm
        # The package looks them up once, for as long as the process runs.
        widget = form.base_fields["regtask"].widget
        with mock.patch.object(widget, "_choices", None):
            page = self.client.get(f"{self.url}periodictask/add/")
        self.assertContains(page, f'<option value="{name}">')


class ModeltranslationTests(PackageTestCase):
    url = "/admin/library/leaflet/"

    def test_a_tab_for_each_language(self):
        page = self.client.get(f"{self.url}add/")
        self.assertOurs(page)
        self.assertNotContains(page, "googleapis")
        tabs = re.findall(r'role="tab" .*?">(\w+)</button>', page.text)
        self.assertEqual(tabs, ["English", "German", "Hebrew"])
        panels = page.text.split('role="tabpanel"')[1:]
        for code, panel in zip(["en", "de", "he"], panels):
            self.assertEqual(
                re.findall(r'data-field="(\w+)"', panel),
                [f"title_{code}", f"subtitle_{code}", f"text_{code}"],
            )
        self.assertIn('data-field="copies"', page.text.split('role="tabpanel"')[0])
        self.assertIn('dir="rtl"', panels[2])

    def test_save(self):
        data = {
            "title_en": "Harbour",
            "title_de": "Hafen",
            "subtitle_en": "Boats",
            "subtitle_de-clear": "on",
            "copies": "3",
        }
        self.assertRedirects(self.client.post(f"{self.url}add/", data), self.url)
        leaflet = Leaflet.objects.get()
        self.assertEqual((leaflet.title_en, leaflet.title_de), ("Harbour", "Hafen"))
        self.assertEqual((leaflet.subtitle_en, leaflet.subtitle_de), ("Boats", None))
        self.assertContains(self.client.get(self.url), "Harbour")
        page = self.client.post(f"{self.url}add/", {**data, "title_en": ""})
        self.assertOurs(page, 422)


class SoloTests(PackageTestCase):
    url = "/admin/library/opening/"

    def test_one_page(self):
        page = self.client.get(self.url)
        self.assertOurs(page)
        self.assertContains(page, "9 to 5")
        self.assertNotContains(page, "Save and add another")
        self.assertNotContains(page, 'class="br-up"')
        response = self.client.post(self.url, {"hours": "8 to 4"})
        self.assertRedirects(response, "/admin/")
        self.assertEqual(Opening.get_solo().hours, "8 to 4")
        self.assertOurs(self.client.get(f"{self.url}history/"))
        self.assertContains(self.client.get(f"{self.url}history/"), "8 to 4")


class WaffleTests(PackageTestCase):
    url = "/admin/waffle/"

    def test_pages(self):
        flag = Flag.objects.create(name="new-basket", note="For testers")
        for name in ["flag", "switch", "sample"]:
            self.assertOurs(self.client.get(f"{self.url}{name}/"))
            self.assertOurs(self.client.get(f"{self.url}{name}/add/"))
        flag.users.add(self.user)
        url = f"{self.url}flag/{flag.pk}/change/"
        page = self.client.get(url)
        self.assertOurs(page)
        self.assertContains(page, 'data-controller="br-raw-id')
        data = {
            "name": "new-basket",
            "users": f"{self.user.pk}",
            "percent": "12.5",
            **{f"{name}_0": "2026-12-24" for name in ["created", "modified"]},
            **{f"{name}_1": "10:00" for name in ["created", "modified"]},
        }
        self.assertRedirects(self.client.post(url, data), f"{self.url}flag/")
        flag.refresh_from_db()
        self.assertEqual(float(flag.percent), 12.5)
        self.assertEqual(list(flag.users.all()), [self.user])

    def test_actions(self):
        switch = Switch.objects.create(name="sale", active=False)
        for action in ["enable_switches", "delete_individually"]:
            self.client.post(
                f"{self.url}switch/",
                {"action": action, "_selected_action": switch.pk, "index": "0"},
            )
            found = Switch.objects.filter(pk=switch.pk, active=True).exists()
            self.assertEqual(found, action == "enable_switches")


def every_address(patterns, prefix="/"):
    """One address for each page, with something in place of its arguments."""
    for pattern in patterns:
        text = prefix + re.sub(r"<[^>]*>", "1", str(pattern.pattern))
        text = re.sub(r"\^|\$|\Z", "", text)
        if isinstance(pattern, URLPattern):
            yield text
        else:
            yield from every_address(pattern.url_patterns, text)


@override_settings(ROOT_URLCONF="urls_otp")
class OtpTests(PackageTestCase):
    login = "/admin/login/"
    password = {"username": "root", "password": "pw"}

    def setUp(self):
        self.device = TOTPDevice.objects.create(user=self.user, name="Phone")

    def code(self, offset=0):
        return f"{totp(self.device.bin_key) + offset:06d}"[-6:]

    def test_the_password_is_not_enough(self):
        page = self.client.post(self.login, self.password)
        self.assertEqual(page.status_code, 422)
        self.assertContains(page, "Enter the code", status_code=422)
        self.assertContains(page, ">Phone</option>", status_code=422)
        self.assertNotContains(page, "/static/admin/", status_code=422)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.get("/admin/"), "/admin/login/?next=/admin/")

    def test_nothing_is_served_before_the_second_step(self):
        """Someone who is logged in elsewhere, with a password only, is a stranger."""
        Book.objects.create(pk=1, name="Secret title")
        half, stranger = Client(), Client()
        half.force_login(self.user)
        addresses = list(every_address(get_resolver().url_patterns))
        self.assertGreater(len(addresses), 150)
        for method in ["get", "post"]:
            for address in addresses:
                with self.subTest(address, method=method):
                    ours = getattr(half, method)(address)
                    theirs = getattr(stranger, method)(address)
                    self.assertEqual(ours.status_code, theirs.status_code)
                    self.assertNotContains(
                        ours, 'class="br-sidebar"', status_code=ours.status_code
                    )
                    if ours.status_code == 200:
                        self.assertRegex(
                            address, r"/(login|logged-in|theme\.css|jsi18n|logout)/?$"
                        )

    def test_log_in_with_both(self):
        device = self.device.persistent_id
        wrong = {**self.password, "otp_device": device, "otp_token": "000000x"}
        page = self.client.post(self.login, wrong)
        self.assertContains(page, "Invalid token", status_code=422)
        self.device.throttle_reset()
        right = {**self.password, "otp_device": device, "otp_token": self.code()}
        self.assertRedirects(self.client.post(self.login, right), "/admin/")
        self.assertContains(self.client.get("/admin/"), 'class="br-sidebar"')

    def test_someone_elses_device(self):
        other = User.objects.create_superuser("other", password="pw")
        StaticDevice.objects.create(user=other, name="Paper").token_set.create(
            token="abc"
        )
        theirs = StaticDevice.objects.get().persistent_id
        data = {**self.password, "otp_device": theirs, "otp_token": "abc"}
        self.assertEqual(self.client.post(self.login, data).status_code, 422)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_code_by_mail(self):
        page = self.client.post(self.login, self.password)
        self.assertNotContains(page, "Send me a code", status_code=422)
        mail = EmailDevice.objects.create(user=self.user, email="root@example.com")
        page = self.client.post(self.login, self.password)
        self.assertContains(page, "Send me a code", status_code=422)
        data = {**self.password, "otp_device": mail.persistent_id}
        page = self.client.post(self.login, {**data, "otp_challenge": "1"})
        self.assertContains(page, "sent by email", status_code=422)
        mail.refresh_from_db()
        response = self.client.post(self.login, {**data, "otp_token": mail.token})
        self.assertRedirects(response, "/admin/")

    def test_nobody_without_a_device(self):
        self.device.delete()
        page = self.client.post(self.login, self.password)
        self.assertContains(page, "has none set up", status_code=422)
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(ROOT_URLCONF="urls")
    def test_devices(self):
        self.client.force_login(self.user)
        url = "/admin/otp_totp/totpdevice/"
        self.assertOurs(self.client.get(url))
        self.assertOurs(self.client.get(f"{url}{self.device.pk}/change/"))
        page = self.client.get(f"{url}{self.device.pk}/config/")
        self.assertOurs(page)
        self.assertContains(page, f'src="{url}{self.device.pk}/qrcode/"')
        self.assertContains(page, "otpauth://totp/")


class SearchBoxTests(PackageTestCase):
    """django-autocomplete-light and django-admin-autocomplete-filter."""

    def setUp(self):
        super().setUp()
        self.quay = Branch.objects.create(name="Quay")
        self.parcel = Parcel.objects.create(name="Tea", branch=self.quay)
        self.parcel.tags.add("dry", "fragile goods")
        self.url = f"/admin/library/parcel/{self.parcel.pk}/change/"

    def test_no_scripts_of_the_packages(self):
        for url in ["/admin/library/parcel/", self.url]:
            page = self.client.get(url)
            self.assertOurs(page)
            for name in ["autocomplete_light/", "jquery", "autocomplete-filter/"]:
                self.assertNotContains(page, name)

    def test_save(self):
        page = self.client.get(self.url).text
        self.assertIn(f'<option value="{self.quay.pk}" selected>Quay</option>', page)
        self.assertIn('<option value="fragile goods" selected>', page)
        data = {"name": "Tea", "branch": self.quay.pk, "tags": ["dry", "two words"]}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual({*self.parcel.tags.names()}, {"dry", "two words"})
        data = {"name": "Tea", "branch": "", "tags": ["one, two"]}
        page = self.client.post(self.url, data)
        self.assertContains(page, "This field is required", status_code=422)

    def test_tags_in_the_history(self):
        data = {"name": "Tea", "branch": self.quay.pk, "tags": ["dry"]}
        self.client.post(self.url, data)
        page = self.client.get(self.url.replace("change", "history"))
        self.assertContains(page, "dry, fragile goods")
        self.assertNotContains(page, "Tag:")

    @skipIf(django.VERSION >= (6, 1), "The package fails there, in Django's admin too.")
    def test_filter(self):
        Parcel.objects.create(name="Rope", branch=Branch.objects.create(name="Loft"))
        url = "/admin/library/parcel/"
        self.assertContains(self.client.get(url), "field_name=branch")
        page = self.client.get(f"{url}?branch__pk__exact={self.quay.pk}")
        self.assertContains(page, "Tea")
        self.assertNotContains(page, "Rope")
        self.assertContains(page, "Quay</strong>")

    def test_check(self):
        found = [p for p in check_model_admins(None) if p.obj is ParcelAdmin]
        self.assertEqual(found, [])


class ArrayTests(TestCase):
    """Without a database that has arrays, so without the field for models."""

    def test_our_boxes(self):
        class NamesForm(forms.Form):
            names = DynamicArrayField(forms.CharField(max_length=5), required=False)

        form = NamesForm(initial={"names": ["Anna", "Ben"]})
        replace_widgets(form)
        self.assertInHTML(
            '<input type="text" name="names" value="Ben" aria-label="Item">',
            str(form["names"]),
        )
        self.assertIn("br-array#add", str(form["names"]))
        for sent, clean in [
            (["", "Anna", "Cleo"], ["Anna", "Cleo"]),
            (['["Anna", "Cleo"]'], ["Anna", "Cleo"]),
        ]:
            form = NamesForm(MultiValueDict({"names": sent}))
            replace_widgets(form)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["names"], clean)

    def test_its_script_is_left_out(self):
        media = forms.Media(
            js=DynamicArrayMixin.Media.js, css=DynamicArrayMixin.Media.css
        )
        self.assertEqual(compat.third_party_media(media), ("", False))


class BrowserTests(BrowserTestCase):
    def test_dragging_a_row_of_a_sortable_list(self):
        record = Record.objects.create(name="Record")
        for place, title in enumerate(["One", "Two", "Three"], 1):
            Track.objects.create(record=record, title=title, place=place)
        page = self.page
        page.goto("/admin/library/track/")
        handles = page.locator(".drag[order]")
        self.expect(handles).to_have_count(3)
        first, last = handles.nth(0).bounding_box(), handles.nth(2).bounding_box()
        page.mouse.move(first["x"] + 4, first["y"] + 4)
        page.mouse.down()
        with page.expect_response("**/*update*/") as answer:
            for step in range(1, 13):
                way = last["y"] + 8 - first["y"]
                page.mouse.move(first["x"] + 4, first["y"] + 4 + way * step / 12)
                page.wait_for_timeout(40)
            page.mouse.up()
        self.assertEqual(answer.value.status, 200)
        titles = Track.objects.order_by("place").values_list("title", flat=True)
        self.assertEqual(list(titles), ["Two", "Three", "One"])
        # A list that stays with Django brings its scripts.
        self.problems[:] = [p for p in self.problems if not p.startswith("Loaded ")]

    def test_boxes_that_search(self):
        for name in ["Loft", "Quay"]:
            Branch.objects.create(name=name)
        page = self.page
        page.goto("/admin/library/parcel/add/")
        page.get_by_label("Name").fill("Heavy")
        branch = page.get_by_role("combobox", name="Branch")
        branch.click()
        self.expect(page.locator("li[role=option]")).to_have_text(["Quay"])
        branch.fill("Mole")
        page.get_by_role("option", name="Mole").click()
        self.expect(branch).to_have_value("Mole")
        others = page.get_by_role("combobox", name="Also to")
        others.fill("Lo")
        page.get_by_role("option", name="Loft").click()
        page.get_by_role("combobox", name="Tags").press_sequentially("new, two words,")
        page.get_by_role("combobox", name="Tags").press_sequentially("last")
        page.get_by_role("button", name="Save", exact=True).click()
        self.expect(page.get_by_text("added successfully")).to_be_visible()
        parcel = Parcel.objects.get()
        self.assertEqual(parcel.branch.name, "Mole")
        self.assertEqual([one.name for one in parcel.also_to.all()], ["Loft"])
        self.assertEqual({*parcel.tags.names()}, {"new", "two words", "last"})
        if django.VERSION >= (6, 1):
            return  # See test_filter().
        page.locator("summary", has_text="Branch").click()
        page.get_by_role("combobox", name="Search Branch").fill("Qua")
        page.get_by_role("option", name="Quay").click()
        self.expect(page.get_by_role("link", name="Heavy")).to_have_count(0)

    def test_typing_takes_the_tick_for_nothing_away(self):
        page = self.page
        page.goto("/admin/library/leaflet/add/")
        page.get_by_label("Title [en]", exact=True).fill("Harbour")
        nothing = page.get_by_label("None").first
        self.expect(nothing).to_be_checked()
        page.get_by_label("Subtitle [en]", exact=True).press_sequentially("Boats")
        self.expect(nothing).not_to_be_checked()
        page.get_by_role("tab", name="German").click()
        page.get_by_label("Title [de]", exact=True).fill("Hafen")
        page.get_by_role("button", name="Save", exact=True).click()
        self.expect(page.get_by_text("added successfully")).to_be_visible()
        leaflet = Leaflet.objects.get()
        self.assertEqual((leaflet.subtitle_en, leaflet.title_de), ("Boats", "Hafen"))

    def test_settings_back_to_their_defaults(self):
        page = self.page
        page.goto("/admin/constance/config/")
        page.get_by_label("SHOP_NAME", exact=True).fill("Quay")
        page.get_by_label("MOST_ITEMS", exact=True).fill("5")
        page.get_by_role("button", name="Reset to default: MOST_ITEMS").click()
        most = page.get_by_label("MOST_ITEMS", exact=True)
        self.expect(most).to_have_value("20")
        self.expect(most).to_be_focused()
        page.get_by_text("Holidays").click()
        back = page.get_by_role("group", name="BACK_AT")
        back.get_by_label("Date").fill("2030-01-01")
        page.get_by_role("button", name="Reset to default: BACK_AT").click()
        self.expect(back.get_by_label("Date")).to_have_value("2027-01-04")
        page.get_by_role("button", name="Save").click()
        self.expect(page.get_by_text("updated successfully")).to_be_visible()
        self.assertEqual((config.SHOP_NAME, config.MOST_ITEMS), ("Quay", 20))

    def test_impersonate(self):
        User.objects.create_superuser("ann", password="pw")
        page = self.page
        page.get_by_role("link", name="Users").first.click()
        # The list replaces itself, which the package's own script misses.
        page.get_by_role("searchbox", name="Search Users").fill("ann")
        page.keyboard.press("Enter")
        self.expect(page.locator("tbody tr")).to_have_count(1)
        page.get_by_role("button", name="Impersonate").click()
        self.expect(page.get_by_text("on behalf of ann")).to_be_visible()
        page.get_by_role(
            "button", name=re.compile("stop impersonating|release")
        ).click()
        self.expect(page.get_by_text("on behalf of ann")).to_have_count(0)
        self.expect(page.locator(".br-account")).to_contain_text("root")

    def test_import_and_export(self):
        page = self.page
        page.get_by_role("link", name="Books").first.click()
        page.get_by_role("link", name="Import").click()
        page.get_by_label("File to import").set_input_files(
            {
                "name": "books.CSV",
                "mimeType": "text/csv",
                "buffer": b"id,name,price,published\n,Emma,6,\n",
            }
        )
        # Follows from the name of the file.
        self.expect(page.get_by_label("Format").locator(":checked")).to_have_text("csv")
        page.get_by_role("button", name="Continue").click()
        page.get_by_role("button", name="Confirm import").click()
        self.expect(page.get_by_text("Import finished")).to_be_visible()

        if not import_export_4:
            return  # Exporting has no columns to choose from.
        page.get_by_role("link", name="Export").click()
        published = page.get_by_label("Published")
        self.expect(published).to_be_visible()
        page.get_by_label("Resource").select_option("Price list")
        self.expect(published).to_be_hidden()
        page.get_by_label("Format").select_option("csv")
        page.get_by_label("All").uncheck()
        page.get_by_label("Name").locator("visible=true").check()
        with page.expect_download() as download:
            page.get_by_role("button", name="Export").click()
        text = download.value.path().read_text()
        self.assertEqual(text.split(), ["name", "Emma"])

    def test_bring_a_version_back(self):
        record = Record.objects.create(name="First")
        record.name = "Second"
        record.save()
        page = self.page
        page.goto(f"/admin/library/record/{record.pk}/change/")
        page.get_by_role("link", name="History").click()
        page.locator("tbody a[href*=history]").last.click()
        self.expect(page.get_by_label("Name")).to_have_value("First")
        page.get_by_role("button", name="Revert").click()
        self.expect(page).to_have_url(re.compile("/library/record/$"))
        record.refresh_from_db()
        self.assertEqual(record.name, "First")
