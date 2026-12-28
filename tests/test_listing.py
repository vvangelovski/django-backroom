import datetime
import html
import itertools
import re
from unittest import mock

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils.html import escape
from shop.admin import ProductAdmin, ShipperAdmin, SupplierAdmin
from shop.models import Category, Customer, Order, Product, Shipper, Supplier

from backroom import theme
from backroom.checks import check_model_admins, check_settings

from . import since
from .test_views import AdminTestCase

URL = "/admin/shop/product/"


class ListTestCase(AdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.bakery = Category.objects.create(name="Bakery")
        cls.loaf = Product.objects.create(
            name="Rye loaf",
            category=cls.bakery,
            unit_price=9,
            status="published",
            available_from=datetime.date(2026, 12, 10),
            description="Dark and dense",
        )

    def names(self, query=""):
        response = self.client.get(URL + query)
        self.assertOwnPage(response)
        return [row.obj.name for row in response.context["list"].rows]


class SearchAndSortTests(ListTestCase):
    def test_search(self):
        self.assertEqual(self.names("?q=rye"), ["Rye loaf"])
        response = self.client.get(URL + "?q=zzz")
        self.assertContains(response, "No products match this search.")

    def test_search_keeps_filters(self):
        response = self.client.get(URL + "?status__exact=draft&o=-1&p=1")
        hidden = response.context["list"].search_hidden
        self.assertCountEqual(hidden, [("status__exact", "draft"), ("o", "-1")])

    def test_sorting_links(self):
        response = self.client.get(URL)
        name, _, _, _, price, *_, restock = response.context["list"].headers
        self.assertEqual(name.direction, "asc")
        self.assertIsNone(restock.sort_url)
        self.assertEqual(self.names(name.sort_url), ["Rye loaf", "Mountain tea"])
        response = self.client.get(URL + price.sort_url)
        price = response.context["list"].headers[4]
        self.assertEqual(price.direction, "asc")
        self.assertEqual(self.names(price.sort_url), ["Rye loaf", "Mountain tea"])


class FilterTests(ListTestCase):
    def filter(self, title, query=""):
        page = self.client.get(URL + query).context["list"]
        return next(f for f in page.filters if f.title == title)

    def test_dropdown(self):
        self.assertEqual(self.names("?status__exact=published"), ["Rye loaf"])
        status = self.filter("status", "?status__exact=published&q=a")
        self.assertEqual(status.summary, "Published")
        self.assertEqual(status.clear_url, "?q=a")

    def test_number_range(self):
        self.assertEqual(self.names("?unit_price__gte=5"), ["Rye loaf"])
        self.assertEqual(self.names("?unit_price__lte=4.50"), ["Mountain tea"])
        self.assertEqual(self.names("?unit_price__gte=5&unit_price__lte=6"), [])
        price = self.filter("unit price", "?unit_price__gte=5&unit_price__lte=6")
        self.assertEqual(price.summary, "5 – 6")

    def test_invalid_range_explains_itself(self):
        response = self.client.get(URL + "?unit_price__gte=abc")
        self.assertContains(response, "Enter a number.")
        self.assertEqual(len(response.context["list"].rows), 2)

    def test_date_range_includes_both_ends(self):
        query = "?available_from__gte=2026-12-10&available_from__lte=2026-12-10"
        self.assertEqual(self.names(query), ["Rye loaf"])

    @override_settings(TIME_ZONE="Asia/Tokyo")
    def test_date_range_on_a_datetime_uses_local_days(self):
        from backroom.filters import DateRangeFilter

        # 16:00 UTC on the 1st is already the 2nd in Tokyo.
        Product.objects.filter(pk=self.loaf.pk).update(
            offer_ends=datetime.datetime(2026, 12, 1, 16, tzinfo=datetime.timezone.utc)
        )
        with mock.patch.object(
            ProductAdmin, "list_filter", [("offer_ends", DateRangeFilter)]
        ):
            day = "?offer_ends__gte=2026-12-02&offer_ends__lte=2026-12-02"
            self.assertEqual(self.names(day), ["Rye loaf"])
            self.assertEqual(self.names(day.replace("-02", "-01")), [])

    def test_text(self):
        self.assertEqual(self.names("?description__icontains=dense"), ["Rye loaf"])

    def test_autocomplete_lists_only_the_chosen_object(self):
        Supplier.objects.create(name="Nordlys")
        labels = [str(c["display"]) for c in self.filter("supplier").choices]
        self.assertEqual(labels, ["All", "None"])
        query = f"?supplier__id__exact={self.supplier.pk}"
        self.assertEqual(self.names(query), ["Mountain tea"])
        self.assertEqual(
            self.filter("supplier", query).summary, escape(self.supplier.name)
        )

    @since(5, 0)
    def test_counts(self):
        response = self.client.get(URL + "?_facets=True")
        self.assertContains(response, "Published (1)")

    def test_one_with_a_template_of_its_own(self):
        # Its choices aren't links with a name, so only the template can show them.
        class LetterFilter(admin.SimpleListFilter):
            title = "letter"
            parameter_name = "letter"
            template = "letters.html"

            def lookups(self, request, model_admin):
                return [("R", "R")]

            def queryset(self, request, queryset):
                return queryset.filter(name__startswith=self.value() or "")

            def choices(self, changelist):
                yield {"value": self.value(), "name": self.parameter_name}

        text = (
            "{% for c in choices %}<form><b>{{ title }}, {{ spec.parameter_name }}</b>"
            '<input name="{{ c.name }}" value="{{ c.value }}"></form>{% endfor %}'
        )
        with mock.patch.object(ProductAdmin, "list_filter", ["status", LetterFilter]):
            (note,) = check_model_admins(None)
        self.assertEqual(note.id, "backroom.I001")
        self.assertIn("LetterFilter has a template of its own, letters.html", note.msg)
        for source, is_shown in [(text, True), (" ", False)]:
            engine = {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "OPTIONS": {
                    **settings.TEMPLATES[0]["OPTIONS"],
                    "loaders": [
                        (
                            "django.template.loaders.locmem.Loader",
                            {"letters.html": source},
                        ),
                        "django.template.loaders.app_directories.Loader",
                    ],
                },
            }
            with self.subTest(source), override_settings(TEMPLATES=[engine]):
                with mock.patch.object(ProductAdmin, "list_filter", [LetterFilter]):
                    self.assertEqual(self.names("?letter=R"), ["Rye loaf"])
                    page = self.client.get(URL + "?letter=R")
                shown = "<b>letter, letter</b>" + '<input name="letter" value="R">'
                self.assertEqual(shown in page.text, is_shown)
                self.assertEqual("Remove filter: letter" in page.text, is_shown)

    def test_our_filters_do_not_break_djangos_admin(self):
        response = self.client.get(
            "/django-admin/shop/product/?unit_price__gte=5&description__icontains=d"
        )
        self.assertContains(response, "Rye loaf")
        self.assertNotContains(response, "Mountain tea")

    def test_date_drilldown(self):
        customer = Customer.objects.create(company="Bistro Lumen")
        for day in ["2025-03-01", "2026-03-01", "2026-04-02", "2026-04-09"]:
            Order.objects.create(customer=customer, ordered=day)
        url = "/admin/shop/order/"

        def step(query):
            response = self.client.get(url + query)
            self.assertOwnPage(response)
            dates = response.context["list"].dates
            return dates, len(response.context["list"].rows)

        dates, count = step("")
        self.assertEqual([c["label"] for c in dates["choices"]], ["2025", "2026"])
        dates, count = step(dates["choices"][1]["url"])
        self.assertEqual(count, 3)
        self.assertEqual(
            [c["label"] for c in dates["choices"]], ["March 2026", "April 2026"]
        )
        dates, count = step(dates["choices"][1]["url"])
        self.assertEqual(count, 2)
        dates, count = step(dates["choices"][0]["url"])
        self.assertEqual((count, dates["choices"]), (1, []))
        self.assertEqual(
            [t["label"] for t in dates["trail"]], ["All dates", "2026", "April 2026"]
        )


class LookupLabelTests(AdminTestCase):
    def test_another_name_in_lookups(self):
        def get_lookup_label(model_admin, obj):
            return f"{obj.name} from {obj.country}"

        supplier = Supplier.objects.create(name="Tea Ltd", country="Kenya")
        self.product.supplier = supplier
        self.product.save()
        name = "Tea Ltd from Kenya"
        with mock.patch.object(
            SupplierAdmin, "get_lookup_label", get_lookup_label, create=True
        ):
            url = "/admin/autocomplete/?app_label=shop&model_name=product"
            found = self.client.get(f"{url}&field_name=supplier&term=tea").json()
            self.assertEqual([item["text"] for item in found["results"]], [name])
            form = self.client.get(f"/admin/shop/product/{self.product.pk}/change/")
            self.assertContains(form, name)


class AutocompleteTests(AdminTestCase):
    url = "/admin/autocomplete/?app_label=shop&model_name=product&field_name="

    def test_results(self):
        Supplier.objects.create(name="Nordlys")
        data = self.client.get(self.url + "supplier&term=pine").json()
        self.assertEqual(
            data["results"],
            [{"id": str(self.supplier.pk), "text": self.supplier.name}],
        )

    def test_pages_without_counting(self):
        for number in range(25):
            Supplier.objects.create(name=f"Nordlys {number:02}")
        url = self.url + "supplier&term=nordlys"
        with CaptureQueriesContext(connection) as queries:
            data = self.client.get(url).json()
        self.assertFalse([q for q in queries if "COUNT(" in q["sql"]])
        self.assertEqual(len(data["results"]), 20)
        self.assertTrue(data["pagination"]["more"])
        data = self.client.get(url + "&page=2").json()
        self.assertEqual(data["results"][0]["text"], "Nordlys 20")
        self.assertFalse(data["pagination"]["more"])
        for page in ("x", "-3", ""):
            data = self.client.get(f"{url}&page={page}").json()
            self.assertEqual(data["results"][0]["text"], "Nordlys 00")

    def test_refusals(self):
        self.assertEqual(self.client.get(self.url + "name").status_code, 403)
        self.assertEqual(self.client.get(self.url + "nope").status_code, 403)
        # Categories have no search_fields.
        self.assertEqual(self.client.get(self.url + "category").status_code, 404)
        self.login_with("view_product")
        self.assertEqual(self.client.get(self.url + "supplier").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url + "supplier").status_code, 302)


class ActionTests(ListTestCase):
    def run_action(self, action, *products, **extra):
        return self.client.post(
            URL,
            {
                "action": action,
                "index": "0",
                "select_across": "0",
                "_selected_action": [p.pk for p in products],
                **extra,
            },
        )

    def test_custom_action(self):
        response = self.run_action("publish", self.product)
        self.assertRedirects(response, URL)
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, "published")

    def test_nothing_selected_or_chosen(self):
        for response in [self.run_action("publish"), self.run_action("", self.product)]:
            self.assertRedirects(response, URL)
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, "draft")

    def test_all_pages_respects_filters(self):
        self.client.post(
            URL + "?category__id__exact=" + str(self.category.pk),
            {
                "action": "delete_selected",
                "index": "0",
                "select_across": "1",
                "_selected_action": [self.product.pk],
                "post": "yes",
            },
        )
        self.assertEqual(list(Product.objects.all()), [self.loaf])

    def test_delete_asks_first(self):
        response = self.run_action("delete_selected", self.product)
        self.assertOwnPage(response)
        self.assertContains(response, "Are you sure")
        self.assertContains(response, 'aria-current="page"')
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())
        response = self.client.post(
            URL,
            {
                "action": "delete_selected",
                "_selected_action": self.product.pk,
                "post": "yes",
            },
        )
        self.assertRedirects(response, URL)
        self.assertFalse(Product.objects.filter(pk=self.product.pk).exists())

    def test_delete_protected(self):
        response = self.client.post(
            "/admin/shop/category/",
            {
                "action": "delete_selected",
                "index": "0",
                "_selected_action": self.category.pk,
            },
        )
        self.assertOwnPage(response)
        self.assertContains(response, "protected related objects")

    def test_delete_needs_permission(self):
        self.login_with("view_product", "change_product")
        response = self.client.get(URL)
        self.assertNotContains(response, "delete_selected")
        self.run_action("delete_selected", self.product, post="yes")
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())


class InlineEditTests(AdminTestCase):
    url = "/admin/shop/shipper/"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.first = Shipper.objects.create(name="Overland", phone="1")
        cls.second = Shipper.objects.create(name="Quick", phone="2")

    def data(self, first="1", second="2"):
        return {
            "_save": "1",
            "form-TOTAL_FORMS": 2,
            "form-INITIAL_FORMS": 2,
            "form-0-id": self.first.pk,
            "form-0-phone": first,
            "form-1-id": self.second.pk,
            "form-1-phone": second,
        }

    def phones(self):
        return list(Shipper.objects.order_by("pk").values_list("phone", flat=True))

    def test_save(self):
        self.assertOwnPage(self.client.get(self.url))
        response = self.client.post(self.url, self.data(second="99"), follow=True)
        self.assertContains(response, "1 shipper was changed successfully.")
        self.assertEqual(self.phones(), ["1", "99"])
        self.assertEqual(LogEntry.objects.count(), 1)

    def test_saves_the_submitted_rows_even_if_the_list_moved(self):
        for number in range(3):
            Shipper.objects.create(name=f"A{number}")
        with mock.patch.object(ShipperAdmin, "list_per_page", 2):
            self.client.post(self.url, self.data(first="7"))
        self.assertEqual(self.phones()[:2], ["7", "2"])

    def test_asks_before_undoing_someone_elses_change(self):
        page = self.client.get(self.url).content.decode()
        opened = {
            name: html.unescape(value)
            for name, value in re.findall(
                r'name="(form-\d-_opened)" value="([^"]*)"', page
            )
        }
        self.assertEqual(len(opened), 2)
        Shipper.objects.filter(pk=self.first.pk).update(phone="55")
        response = self.client.post(self.url, {**self.data(second="8"), **opened})
        self.assertEqual(response.status_code, 302)
        # The first row wasn't touched here, so the other change stays.
        self.assertEqual(self.phones(), ["55", "8"])
        response = self.client.post(self.url, {**self.data(first="7"), **opened})
        self.assertContains(response, "55", status_code=422)
        self.assertEqual(self.phones(), ["55", "8"])

    def test_errors(self):
        response = self.client.post(self.url, self.data(first="x" * 31))
        self.assertOwnPage(response, status=422)
        self.assertContains(response, "at most 30 characters", status_code=422)
        self.assertEqual(self.phones(), ["1", "2"])

    def test_view_only(self):
        self.login_with("view_shipper")
        self.assertNotContains(self.client.get(self.url), 'name="_save"')
        response = self.client.post(self.url, self.data(first="7"))
        self.assertEqual(response.status_code, 403)

    def test_object_permission(self):
        first = self.first.pk

        def may_change(self, request, obj=None):
            return obj is None or obj.pk != first

        with mock.patch.object(ShipperAdmin, "has_change_permission", may_change):
            response = self.client.get(self.url)
            self.assertNotContains(response, 'name="form-0-phone"')
            self.assertContains(response, 'name="form-1-phone"')
            # Only a forged request has it. Nothing on the page is saved then.
            response = self.client.post(self.url, self.data(first="7", second="8"))
            self.assertEqual(response.status_code, 403)
            self.assertEqual(self.phones(), ["1", "2"])
            # As the page sends it, without the first row's boxes.
            data = self.data(second="8")
            data = {k: v for k, v in data.items() if k != "form-0-phone"}
            self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.phones(), ["1", "8"])


class ThemeTests(SimpleTestCase):
    def test_any_brand_colour_stays_readable(self):
        for red in range(0, 256, 51):
            for green in range(0, 256, 51):
                for blue in range(0, 256, 51):
                    css = theme.stylesheet(f"#{red:02x}{green:02x}{blue:02x}")
                    colours = {
                        name: [theme._parse(c.strip()) for c in pair.split(",")]
                        for name, pair in (
                            (
                                line.split(":")[0].strip().replace("--br-", "", 1),
                                line.split("(")[1][:-2],
                            )
                            for line in css.splitlines()
                            if "light-dark" in line
                        )
                    }
                    for mode in (0, 1):
                        self.assertGreaterEqual(
                            theme.contrast(
                                colours["brand"][mode], colours["on-brand"][mode]
                            ),
                            4.5,
                        )
                    self.assertGreaterEqual(
                        theme.contrast(colours["accent"][0], theme.WHITE), 4.5
                    )
                    self.assertGreaterEqual(
                        theme.contrast(colours["accent"][1], theme.DARK_SURFACE), 4.5
                    )

    def test_any_sidebar_colour_stays_readable(self):
        def shades(css):
            found = re.findall(r"--br-sidebar-(\w+): light-dark\((.+), (.+)\);", css)
            for mode in (1, 2):
                yield {pair[0]: theme._parse(pair[mode]) for pair in found}

        steps = range(0, 256, 51)
        for colour in itertools.product(steps, repeat=3):
            for accent in ("#7a2e3b", "#ffe600", theme._hex(colour)):
                for shade in shades(theme.stylesheet(accent, theme._hex(colour))):
                    # What app.css has for text in the dark theme.
                    text = theme._parse("#e6eaeb")
                    for behind in ("panel", "surface", "hover", "chosen"):
                        for front in (text, shade["muted"], shade["accent"]):
                            ratio = theme.contrast(front, shade[behind])
                            self.assertGreaterEqual(ratio, 4.5, (colour, behind))
                    for behind in ("panel", "surface"):
                        edge = theme.contrast(shade["control"], shade[behind])
                        self.assertGreaterEqual(edge, 3, (colour, behind))

    def test_sidebar_has_a_colour_only_if_asked(self):
        plain = theme.stylesheet("#7a2e3b")
        self.assertNotIn("sidebar", plain)
        same = theme.stylesheet("#7a2e3b", "accent")
        self.assertEqual(same, theme.stylesheet("#7a2e3b", "#7a2e3b"))
        self.assertTrue(same.startswith(plain))
        with self.settings(BACKROOM={"SIDEBAR_COLOR": "#302161"}):
            self.assertContains(self.client.get("/admin/theme.css"), "#302161")
            page = self.client.get("/admin/login/")
            self.assertContains(page, "theme.css?%230b6157&amp;%23302161")

    def test_served_without_logging_in(self):
        response = self.client.get("/admin/theme.css")
        self.assertEqual(response["Content-Type"], "text/css")
        self.assertContains(response, "#7a2e3b")


class SettingsTests(AdminTestCase):
    def test_sidebar_hides_what_the_user_cannot_open(self):
        self.login_with("view_product")
        sections = self.client.get("/admin/").context["sidebar"]
        self.assertEqual([s["title"] for s in sections], ["Catalogue"])
        self.assertEqual([i["label"] for i in sections[0]["items"]], ["Products"])

    @override_settings(BACKROOM={})
    def test_defaults(self):
        response = self.client.get("/admin/")
        self.assertOwnPage(response)
        self.assertEqual(
            [s["title"] for s in response.context["sidebar"]],
            ["Authentication and Authorization", "Desk", "Shop"],
        )

    @override_settings(BACKROOM={"STYLES": ["shop/brand.css"]})
    def test_project_stylesheets_come_last(self):
        html = self.client.get("/admin/").text
        self.assertGreater(
            html.index("/static/shop/brand.css"), html.index("theme.css")
        )

    def test_checks(self):
        self.assertEqual(check_settings(None), [])
        bad = {
            "ACCENT": "red",
            "SIDEBAR_COLOR": "purple",
            "COLOUR": 1,
            "SIDEBAR": [{"title": "x", "items": ["shop.Nope", {"label": "y"}]}],
        }
        with self.settings(BACKROOM=bad):
            self.assertEqual(
                [problem.id for problem in check_settings(None)],
                [
                    "backroom.W001",
                    "backroom.E001",
                    "backroom.E014",
                    "backroom.E002",
                    "backroom.E003",
                ],
            )

    def test_registered_site_is_left_alone(self):
        self.assertIsNone(
            admin.site._registry[Product].delete_selected_confirmation_template
        )
        self.assertEqual(admin.site.name, "admin")
