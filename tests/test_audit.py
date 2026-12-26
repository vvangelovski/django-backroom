"""
``manage.py backroom_audit``. What each page should be is written out here, and compared
with the page that's really served as well, since both use the same rule.
"""

import functools
import gc
import json
import tempfile
from io import StringIO
from unittest import mock

from django.contrib import admin
from django.contrib.admin import AdminSite
from django.core.management import CommandError, call_command
from django.http import HttpResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path
from shop.models import Category, Customer, Supplier

from backroom import audit, compat
from backroom.checks import check_model_admins, check_templates

from .test_overrides import OverrideTestCase, own_templates

OURS = dict.fromkeys(["list", "form", "form_popup", "delete", "history"], "backroom")
TEMPLATE = "{% extends 'admin/change_form.html' %}"


def run(*args):
    out, err = StringIO(), StringIO()
    call_command("backroom_audit", *args, stdout=out, stderr=err)
    return out.getvalue()


class AuditTestCase(OverrideTestCase):
    def setUp(self):
        super().setUp()
        gc.collect()  # Sites of other tests.

    def mount(self, *registrations, **options):
        site = super().mount(*registrations, **options)
        # It may outlive the test, and other tests look at every site there is.
        self.addCleanup(site._registry.clear)
        return site

    def named(self, name):
        return functools.partial(AdminSite, name=name)

    def entries(self, site, model=Category):
        """By page, for one model."""
        found = [
            entry
            for entry in audit.report([site])["pages"]
            if entry["model"] == model.__name__
        ]
        return {entry["page"]: entry for entry in found}

    def served(self):
        """Who really draws each page of a category, by the templates that were used."""
        start = "/admin/shop/category/"
        one = f"{start}{self.category.pk}/"
        found = {}
        for page, address in {
            "list": start,
            "form": f"{one}change/",
            "form_popup": f"{one}change/?_popup=1",
            "delete": f"{one}delete/",
            "history": f"{one}history/",
        }.items():
            names = [t.name for t in self.client.get(address).templates if t.name]
            ours = "backroom/base.html" in names
            self.assertNotEqual(ours, "admin/base.html" in names, names)
            found[page] = "backroom" if ours else "django"
        return found

    def assertPages(self, site, **others):
        """All pages are ours but these, in the report and in fact."""
        expected = {**OURS, **others}
        for debug in (True, False):
            with self.subTest(DEBUG=debug), override_settings(DEBUG=debug):
                entries = self.entries(site)
                found = {page: entry["renderer"] for page, entry in entries.items()}
                self.assertEqual(found, expected)
                self.assertEqual(self.served(), expected)
        return entries


class PageTests(AuditTestCase):
    def test_a_plain_class(self):
        site = self.mount((Category, admin.ModelAdmin))
        entries = self.assertPages(site)
        for entry in entries.values():
            self.assertEqual(entry["decision"], "default")
            self.assertEqual(entry["customizations"], [])
            self.assertFalse(entry["review"])
            self.assertTrue(entry["certain"])

    def test_a_template_for_one_model(self):
        site = self.mount((Category, admin.ModelAdmin))
        name = "admin/shop/category/change_form.html"
        with own_templates({name: TEMPLATE}):
            entries = self.assertPages(site, form="django")
        form, popup = entries["form"], entries["form_popup"]
        self.assertEqual(form["decision"], "automatic")
        self.assertEqual(form["customizations"], [{"name": name, "defined_in": None}])
        self.assertTrue(form["review"])
        # The pop-up leaves out what the template adds.
        self.assertEqual(popup["decision"], "default")
        self.assertEqual(popup["customizations"], form["customizations"])
        self.assertTrue(popup["review"])
        self.assertFalse(entries["list"]["review"])

    def test_a_method_of_a_base_class(self):
        class Base(admin.ModelAdmin):
            def render_change_form(self, request, context, *args, **kwargs):
                return super().render_change_form(request, context, *args, **kwargs)

        class Tea(Base):
            pass

        entries = self.assertPages(self.mount((Category, Tea)), form="django")
        (found,) = entries["form"]["customizations"]
        self.assertEqual(found["name"], "render_change_form")
        self.assertTrue(found["defined_in"].endswith(".Base"))

    def test_chosen_on_the_class(self):
        class Left(admin.ModelAdmin):
            django_pages = ["form"]

        site = self.mount((Category, Left))
        entries = self.assertPages(site, form="django", form_popup="django")
        for entry in entries.values():
            self.assertEqual(entry["decision"], "explicit")
            self.assertTrue(entry["decided_by"].endswith(".Left"))
            self.assertFalse(entry["review"])

    def test_chosen_on_the_instance(self):
        class Own(admin.ModelAdmin):
            def __init__(self, *args):
                super().__init__(*args)
                self.django_pages = ["history"]

        entries = self.assertPages(self.mount((Category, Own)), history="django")
        self.assertEqual(entries["history"]["decision"], "explicit")

    def test_an_empty_choice_on_the_class_itself(self):
        class Moved(admin.ModelAdmin):
            change_form_template = "crm/form.html"
            django_pages = []

        with own_templates({"crm/form.html": TEMPLATE}):
            entries = self.assertPages(self.mount((Category, Moved)))
        self.assertEqual(entries["form"]["decision"], "explicit")
        self.assertEqual(len(entries["form"]["customizations"]), 1)
        self.assertFalse(entries["form"]["review"])

    def test_an_inherited_choice(self):
        class Base(admin.ModelAdmin):
            change_form_template = "crm/form.html"
            django_pages = []

        class Fees(Base):
            change_list_template = "crm/fees.html"

        with own_templates({"crm/form.html": TEMPLATE, "crm/fees.html": ""}):
            entries = self.assertPages(self.mount((Category, Fees)))
            (warning,) = check_model_admins(None)
        page = entries["list"]
        self.assertEqual(page["decision"], "inherited")
        self.assertTrue(page["decided_by"].endswith(".Base"))
        self.assertTrue(page["review"])
        self.assertEqual(page["customizations"][0]["name"], "change_list_template")
        self.assertIn("leaves out change_list_template", page["reason"])
        # Check W004 says the same of the list, and nothing of the form: whoever wrote
        # Base knew about its template.
        self.assertEqual(warning.id, "backroom.W004")
        self.assertIn("The list page of Fees is Backroom's", warning.msg)
        self.assertFalse(entries["form"]["review"])

    def test_an_inherited_choice_and_a_template_file(self):
        class Base(admin.ModelAdmin):
            django_pages = []

        class Fees(Base):
            pass

        site = self.mount((Category, Fees))
        with own_templates({"admin/shop/category/change_form.html": TEMPLATE}):
            entries = self.assertPages(site)
        self.assertTrue(entries["form"]["review"])

    def test_an_inherited_choice_of_djangos_page(self):
        class Base(admin.ModelAdmin):
            django_pages = ["list"]

        class Fees(Base):
            pass

        entries = self.assertPages(self.mount((Category, Fees)), list="django")
        self.assertEqual(entries["list"]["decision"], "inherited")

    def test_a_template_that_was_moved_over(self):
        site = self.mount((Category, admin.ModelAdmin))
        files = {
            "admin/shop/category/change_form.html": TEMPLATE,
            "backroom/shop/category/form.html": "{% extends 'backroom/form.html' %}",
        }
        with own_templates(files):
            entries = self.assertPages(site)
        self.assertFalse(entries["form"]["review"])
        self.assertFalse(entries["form_popup"]["review"])

    def test_two_sites(self):
        class Left(admin.ModelAdmin):
            django_pages = ["list"]

        one = self.mount((Category, Left), site_class=self.named("one"))
        two = self.mount((Category, admin.ModelAdmin), site_class=self.named("two"))
        before = [
            {model: (id(a), dict(vars(a))) for model, a in compat.model_admins(site)}
            for site in (one, two)
        ]
        addresses = [str(p.pattern) for p in one.get_urls()]
        lists = {
            entry["site"]: entry["renderer"]
            for entry in audit.report([two, one])["pages"]
            if entry["page"] == "list"
        }
        self.assertEqual(lists, {"one": "django", "two": "backroom"})
        after = [
            {model: (id(a), dict(vars(a))) for model, a in compat.model_admins(site)}
            for site in (one, two)
        ]
        self.assertEqual(after, before)
        self.assertEqual([str(p.pattern) for p in one.get_urls()], addresses)

    def test_a_template_for_the_whole_admin(self):
        site = self.mount((Category, admin.ModelAdmin))
        with own_templates({"admin/base_site.html": "{% extends 'admin/base.html' %}"}):
            (warning,) = check_templates(None)
            found = audit.report([site])
            text = audit.as_text(found)
        self.assertEqual(warning.id, "backroom.W003")
        self.assertEqual(found["site_wide_templates"], ["admin/base_site.html"])
        self.assertEqual({entry["renderer"] for entry in found["pages"]}, {"backroom"})
        self.assertEqual(found["summary"]["review"], 0)
        self.assertIn("backroom.W003", text)
        self.assertIn("admin/base_site.html", text)


class OwnCodeTests(AuditTestCase):
    def test_a_view_that_decides_when_it_is_asked(self):
        class Income(admin.ModelAdmin):
            def changelist_view(self, request, extra_context=None):
                if "plain" in request.GET:
                    return HttpResponse("Income")
                return super().changelist_view(request, extra_context)

        entries = self.assertPages(self.mount((Category, Income)))
        self.assertFalse(entries["list"]["certain"])
        self.assertIn("changelist_view()", entries["list"]["reason"])
        self.assertTrue(entries["form"]["certain"])

    def test_a_form_view_without_super(self):
        class Own(admin.ModelAdmin):
            def change_view(self, request, object_id, form_url="", extra_context=None):
                return self.render_change_form(request, {})

        entries = self.entries(self.mount((Category, Own)))
        self.assertEqual(entries["form"]["renderer"], "django")
        self.assertEqual(entries["form"]["customizations"][0]["name"], "change_view()")
        # The class draws its pop-up too, whatever Backroom would do.
        self.assertFalse(entries["form"]["certain"])
        self.assertFalse(entries["form_popup"]["certain"])

    def test_a_view_of_its_own_at_one_of_the_addresses(self):
        class Own(admin.ModelAdmin):
            def get_urls(self):
                view = path("", self.show, name="shop_category_changelist")
                return [view, *super().get_urls()]

            def show(self, request):
                return HttpResponse("Mine")

        entries = self.entries(self.mount((Category, Own)))
        self.assertFalse(entries["list"]["certain"])
        self.assertIn("get_urls()", entries["list"]["reason"])
        self.assertTrue(entries["delete"]["certain"])

    def test_an_address_that_was_left_out(self):
        class Kept(admin.ModelAdmin):
            def get_urls(self):
                return [u for u in super().get_urls() if "delete" not in str(u.name)]

        entries = self.entries(self.mount((Category, Kept)))
        self.assertEqual(entries["delete"]["renderer"], "none")
        self.assertEqual(entries["history"]["renderer"], "backroom")
        address = f"/admin/shop/category/{self.category.pk}/delete/"
        self.assertNotIn(self.client.get(address).status_code, [200, 403])


class CommandTests(AuditTestCase):
    def test_json(self):
        with self.assertNumQueries(0):
            text = run("--format", "json")
        found = json.loads(text)
        self.assertEqual(found["version"], 1)
        self.assertEqual(found["scope"], "registrations")
        self.assertTrue(found["complete"])
        self.assertEqual(found["errors"], [])
        shop = [e for e in found["pages"] if (e["app"], e["model"]) == ("shop", "Tag")]
        self.assertEqual({e["page"] for e in shop}, set(OURS))
        self.assertEqual(len(found["pages"]), found["summary"]["pages"])
        self.assertEqual(run("--format", "json"), text)

    def test_order_does_not_depend_on_the_sites(self):
        one = self.mount(
            (Supplier, admin.ModelAdmin),
            (Category, admin.ModelAdmin),
            site_class=self.named("one"),
        )
        two = self.mount((Customer, admin.ModelAdmin), site_class=self.named("two"))
        found = audit.report([two, one])
        self.assertEqual(found, audit.report([one, two]))
        names = [(e["site"], e["model"]) for e in found["pages"] if e["page"] == "list"]
        self.assertEqual(
            names, [("one", "Category"), ("one", "Supplier"), ("two", "Customer")]
        )

    def test_no_paths_of_this_computer(self):
        site = self.mount((Category, admin.ModelAdmin))
        name = "admin/shop/category/change_form.html"
        with own_templates({name: TEMPLATE, "admin/base_site.html": ""}):
            text = json.dumps(audit.report([site]))
        self.assertIn(name, text)
        self.assertNotIn(tempfile.gettempdir(), text)

    def test_text_starts_with_the_exceptions(self):
        class Left(admin.ModelAdmin):
            django_pages = ["history"]

        class Totals(admin.ModelAdmin):
            change_list_template = "crm/totals.html"

        with own_templates({"crm/totals.html": ""}):
            site = self.mount(
                (Category, admin.ModelAdmin), (Supplier, Left), (Customer, Totals)
            )
            text = audit.as_text(audit.report([site]))
        self.assertIn("1 site, 3 models, 15 pages: 13 Backroom's, 2 Django's.", text)
        places = [
            text.index(words)
            for words in ("Look at these", "shop.Customer", "shop.Supplier")
        ]
        self.assertEqual(places, sorted(places))
        self.assertLess(places[-1], text.index("shop.Category"))
        self.assertIn("change_list_template", text)

    def test_what_a_project_prints_stays_out(self):
        class Loud(admin.ModelAdmin):
            def get_urls(self):
                print("hello")
                return super().get_urls()

        self.mount((Category, Loud))
        with mock.patch("sys.stdout", new=StringIO()) as printed:
            json.loads(run("--format", "json"))
        self.assertEqual(printed.getvalue(), "")

    def test_a_run_that_is_not_complete(self):
        class Broken(admin.ModelAdmin):
            def get_urls(self):
                if self.fails:
                    raise ValueError("/home/ana/secret")
                return super().get_urls()

            fails = False

        site = self.mount(
            (Category, Broken),
            (Supplier, admin.ModelAdmin),
            site_class=self.named("broken"),
        )
        self.addCleanup(setattr, Broken, "fails", False)
        Broken.fails = True
        out = StringIO()
        with self.assertRaisesMessage(CommandError, "isn't complete"):
            call_command("backroom_audit", "--format", "json", stdout=out)
        found = json.loads(out.getvalue())
        self.assertFalse(found["complete"])
        (error,) = found["errors"]
        self.assertEqual(
            (error["site"], error["model"], error["error"]),
            (site.name, "Category", "ValueError"),
        )
        self.assertNotIn("/home/ana", out.getvalue())
        models = {e["model"] for e in found["pages"] if e["site"] == site.name}
        self.assertEqual(models, {"Supplier"})

    @override_settings(ROOT_URLCONF="no.such.module")
    def test_addresses_that_do_not_load(self):
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command("backroom_audit", stdout=out)
        self.assertIn("ROOT_URLCONF", out.getvalue())
        self.assertIn("shop.Category", out.getvalue())


class RuleTests(SimpleTestCase):
    def test_who_draws_a_page(self):
        def rule(page, chosen, reasons=(), is_popup=False):
            return compat.is_djangos_page(page, chosen, lambda: reasons, is_popup)

        self.assertFalse(rule("form", None))
        self.assertTrue(rule("form", None, ["a template"]))
        self.assertFalse(rule("form", [], ["a template"]))
        self.assertTrue(rule("form", ["form"]))
        self.assertFalse(rule("form", ["list"], ["a template"]))
        self.assertFalse(rule("form", None, ["a template"], is_popup=True))
        self.assertTrue(rule("form", ["form"], is_popup=True))
        self.assertFalse(rule("list", ["list"], is_popup=True))
