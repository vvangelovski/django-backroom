"""Actions, the home page, the search box, and longer or odder inlines."""

import json
import re
from decimal import Decimal
from html import unescape
from unittest import mock
from urllib.parse import quote

from django import forms
from django.contrib import admin
from django.http import HttpResponse, QueryDict
from django.test import SimpleTestCase, override_settings
from django.utils import translation
from shop.admin import OrderAdmin, OrderLineInline, SupplierAdmin
from shop.models import Customer, Order, OrderLine, Product, Supplier

from backroom import search
from backroom.checks import check_model_admins
from backroom.dashboard import Chart, Number, Table
from backroom.replacing import replace_widgets
from backroom.widgets import ArrayInput

from .test_forms import patch_admin
from .test_views import AdminTestCase


class ActionTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Bistro Lumen")
        self.order = Order.objects.create(customer=customer)
        self.base = "/admin/shop/order"

    def run_action(self, place, name, **extra):
        return self.client.post(
            f"{self.base}/{place}-action/{name}/{self.order.pk}/", **extra
        )

    def test_buttons_follow_permissions_and_state(self):
        page = self.client.get(f"{self.base}/{self.order.pk}/change/")
        self.assertContains(page, "Mark as shipped")
        self.assertNotContains(page, "Refund</button>")
        self.assertContains(self.client.get(f"{self.base}/"), "Mark as shipped")
        self.login_with("view_order")
        page = self.client.get(f"{self.base}/{self.order.pk}/change/")
        self.assertNotContains(page, "Mark as shipped")
        self.assertEqual(self.run_action("row", "mark_shipped").status_code, 403)

    def test_run(self):
        response = self.run_action("row", "mark_shipped")
        self.assertRedirects(response, f"{self.base}/")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "shipped")
        # Not a second time, even if an old page still has the button.
        response = self.run_action("row", "mark_shipped", follow=True)
        self.assertContains(response, "“Mark as shipped” isn’t possible for Order")
        response = self.run_action("object", "refund")
        self.assertRedirects(response, f"{self.base}/{self.order.pk}/change/")

    def test_only_named_methods_by_post(self):
        self.assertEqual(self.run_action("row", "refund").status_code, 404)
        self.assertEqual(self.run_action("object", "delete_model").status_code, 404)
        url = f"{self.base}/row-action/mark_shipped/{self.order.pk}/"
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_change_permission_is_the_default(self):
        patch_admin(
            self,
            OrderAdmin,
            row_actions=["ping"],
            ping=lambda self, request, obj: HttpResponse("pong"),
        )
        self.assertEqual(self.run_action("row", "ping").content, b"pong")
        self.login_with("view_order")
        self.assertEqual(self.run_action("row", "ping").status_code, 403)

    def test_missing_method_is_reported(self):
        patch_admin(self, OrderAdmin, row_actions=["nope"])
        ids = [problem.id for problem in check_model_admins(None)]
        self.assertEqual(ids, ["backroom.E007"])


class HomeTests(AdminTestCase):
    def test_example_dashboard(self):
        customer = Customer.objects.create(company="Bistro Lumen")
        order = Order.objects.create(customer=customer)
        OrderLine.objects.create(order=order, product=self.product, unit_price=2)
        self.client.post(
            f"/admin/shop/order/row-action/mark_shipped/{order.pk}/", follow=True
        )
        response = self.client.get("/admin/")
        self.assertOwnPage(response)
        self.assertContains(response, "Sales a month")
        self.assertContains(response, 'data-value="2')
        self.assertContains(response, "Your recent changes")
        self.assertContains(response, f'href="/admin/shop/order/{order.pk}/change/"')

    def test_nothing_shown_without_permission(self):
        self.login_with("view_tag")
        self.assertNotContains(self.client.get("/admin/"), "Sales a month")

    @override_settings(BACKROOM={"HOME": "tests.test_extras.own_page"})
    def test_replace_the_page(self):
        self.assertEqual(self.client.get("/admin/").content, b"mine")

    @override_settings(BACKROOM={})
    def test_without_a_dashboard(self):
        self.assertContains(self.client.get("/admin/"), "Products")


def own_page(request):
    return HttpResponse("mine")


class PartTests(SimpleTestCase):
    def test_chart_checks_its_data(self):
        for bad in [
            {"labels": ["a"], "series": {"x": [1, 2]}},
            {"labels": ["a"], "series": {str(n): [1] for n in range(9)}},
            {"labels": ["a"], "series": {"x": [1]}, "kind": "pie"},
            {"labels": ["a"], "series": {str(n): [1] for n in range(9)}},
        ]:
            with self.subTest(bad), self.assertRaises(ValueError):
                Chart("Title", **bad)

    def test_table_links(self):
        table = Table("Title", ["A"], [[("x", "/x/")], ["y"]])
        self.assertEqual(table.cells, [[("x", "/x/")], [("y", "")]])
        self.assertEqual(Number("A", 1).width, "small")


class SearchTests(AdminTestCase):
    def search(self, term):
        response = self.client.get("/admin/search/", {"term": term})
        return [(r["group"], r["text"]) for r in response.json()["results"]]

    def test_pages_and_records(self):
        self.assertIn(("Catalogue", "Products"), self.search("prod"))
        self.assertIn(("Products", "Mountain tea"), self.search("mountain"))
        response = self.client.get("/admin/search/", {"term": "mountain"})
        target = json.loads(response.json()["results"][0]["id"])
        self.assertEqual(
            target["url"], f"/admin/shop/product/{self.product.pk}/change/"
        )

    def test_permissions(self):
        self.login_with("view_tag")
        self.assertEqual(self.search("mountain"), [])
        self.assertEqual(self.search("prod"), [])
        self.client.logout()
        self.assertEqual(self.client.get("/admin/search/?term=x").status_code, 302)

    def test_one_that_fails_leaves_the_others(self):
        # A foreign key by itself can't be searched.
        with mock.patch.object(OrderAdmin, "search_fields", ["customer"]):
            Order.objects.create(customer=Customer.objects.create(company="B"))
            with self.assertLogs("backroom", "ERROR") as logged:
                found = self.search("mountain")
        self.assertIn(("Products", "Mountain tea"), found)
        self.assertIn(("Orders", "The search failed here. Open the list"), found)
        self.assertIn("Can't search shop.Order", logged.output[0])

    def test_a_database_error_leaves_the_others(self):
        def fail(queryset):
            list(queryset.extra(where=["no_such_column = 1"]))

        def raise_own(queryset):
            raise LookupError("Pick a team first.")

        def name(supplier):
            raise LookupError

        Supplier.objects.create(name="Mountain farm")
        for broken in (fail, raise_own):
            with self.subTest(broken.__name__), mock.patch.object(
                OrderAdmin,
                "get_search_results",
                lambda self, request, queryset, term, broken=broken: broken(queryset),
            ), self.assertLogs("backroom", "ERROR"):
                self.assertIn(("Products", "Mountain tea"), self.search("mountain"))
        with mock.patch.object(Supplier, "__str__", name), self.assertLogs("backroom"):
            self.assertIn(("Products", "Mountain tea"), self.search("mountain"))

    def test_slow_ones_are_left_to_their_list(self):
        self.addCleanup(search.slow.clear)
        link = ("Products", "All products that match")
        with mock.patch.object(search, "SLOW", -1):
            self.assertIn(("Products", "Mountain tea"), self.search("mountain"))
        found = self.search("mountain")
        self.assertIn(link, found)
        self.assertNotIn(("Products", "Mountain tea"), found)
        # The project's own choice counts more.
        with override_settings(BACKROOM={"SEARCH": ["shop.Product"]}):
            self.assertIn(("Products", "Mountain tea"), self.search("mountain"))
        search.slow.clear()
        with mock.patch.object(search, "ENOUGH", -1):
            self.assertIn(link, self.search("mountain"))

    def test_name_and_number_as_shown(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        self.assertIn(("Orders", str(order)), self.search(f"order {order.pk}"))
        response = self.client.get("/admin/shop/order/", {"q": f"Order {order.pk}"})
        self.assertEqual(response.context["cl"].result_count, 1)
        # Not if something is really called that.
        Product.objects.create(name="Product tea", category=self.category, unit_price=1)
        self.assertEqual(self.search("product tea"), [("Products", "Product tea")])

    def test_link_to_the_rest(self):
        for number in range(6):
            Customer.objects.create(company=f"Bistro {number}")
        self.assertEqual(
            self.search("bistro")[-1], ("Customers", "All customers that match")
        )

    def test_a_record_named_by_a_secret(self):
        supplier = Supplier.objects.create(name="Tea Ltd", country="abc123")
        with mock.patch.object(
            Supplier, "__str__", lambda self: self.country
        ), mock.patch.object(SupplierAdmin, "secret_fields", ["country"], create=True):
            self.assertEqual(
                self.search("tea ltd"), [("Suppliers", "All suppliers that match")]
            )
        self.assertEqual(self.search("tea ltd"), [("Suppliers", str(supplier))])

    @override_settings(BACKROOM={"SEARCH": ["shop.Supplier"]})
    def test_limited_to_some_models(self):
        self.assertEqual(self.search("mountain"), [])
        self.assertEqual(self.search("pine"), [("Suppliers", "Harbour <& Pine>")])


class PagedInlineTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(company="Bistro Lumen")
        self.order = Order.objects.create(customer=customer)
        self.lines = [
            OrderLine.objects.create(
                order=self.order,
                product=Product.objects.create(
                    name=f"P{number}", category=self.category, unit_price=1
                ),
                unit_price=1,
            )
            for number in range(5)
        ]

        class Paged(admin.TabularInline):
            model = OrderLine
            per_page = 2
            extra = 0

        patch_admin(self, OrderAdmin, inlines=[Paged])
        self.url = f"/admin/shop/order/{self.order.pk}/change/?lines-page=2"

    def test_edit_the_second_page(self):
        response = self.client.get(self.url)
        self.assertContains(response, "3 to 4 of 5")
        self.assertContains(response, 'href="?lines-page=3">3</a>')
        self.assertContains(response, '<span aria-current="page">2</span>')
        inline = response.context["below"][-1]
        self.assertEqual([i.original for i in inline.items], self.lines[2:4])
        data = {
            "customer": self.order.customer_id,
            "status": "open",
            "ordered": "2026-12-20",
            "lines-TOTAL_FORMS": 2,
            "lines-INITIAL_FORMS": 2,
        }
        for index, line in enumerate(self.lines[2:4]):
            data.update(
                {
                    f"lines-{index}-id": line.pk,
                    f"lines-{index}-order": self.order.pk,
                    f"lines-{index}-product": line.product_id,
                    f"lines-{index}-unit_price": 1,
                    f"lines-{index}-quantity": 7,
                    f"lines-{index}-position": 0,
                }
            )
        # Someone deletes an earlier line meanwhile, which shifts the pages.
        self.lines[0].delete()
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(
            list(self.order.lines.values_list("quantity", flat=True)), [1, 7, 7, 1]
        )

    def test_cannot_be_sortable_too(self):
        patch_admin(self, OrderLineInline, per_page=2)
        patch_admin(self, OrderAdmin, inlines=[OrderLineInline])
        ids = [problem.id for problem in check_model_admins(None)]
        self.assertEqual(ids, ["backroom.E006"])


class ArrayTests(SimpleTestCase):
    def make_form(self, *args, **kwargs):
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            sizes = SimpleArrayField(forms.IntegerField(), required=False)
            names = SimpleArrayField(forms.CharField(), required=False)

        form = Form(*args, **kwargs)
        replace_widgets(form)
        return form

    def test_one_box_per_item(self):
        form = self.make_form(initial={"names": ["a, b", "c"]})
        self.assertIsInstance(form.fields["names"].widget, ArrayInput)
        self.assertInHTML(
            '<input type="text" name="names" value="a, b" aria-label="Item">',
            str(form["names"]),
        )

    def test_items_with_commas_survive(self):
        data = QueryDict("names=&names=a, b&names=&names=c&sizes=&sizes=4")
        form = self.make_form(data, initial={"names": ["a, b", "c"], "sizes": [4]})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data, {"names": ["a, b", "c"], "sizes": [4]})
        self.assertFalse(form.has_changed())

    def test_several_typed_in_one_box(self):
        """As in Django's one box, unless commas belong to the items."""
        for sent, start, expected in [
            ("names=&names=a, b", [], ["a", "b"]),
            ("names=&names=x&names=a,b,", ["x"], ["x", "a", "b"]),
            ("names=" + quote('["a,b"]'), [], ["a", "b"]),
            ("names=&names=x, y&names=a,b", ["x, y"], ["x, y", "a,b"]),
        ]:
            with self.subTest(sent):
                form = self.make_form(QueryDict(sent), initial={"names": start})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["names"], expected)
        # In a number it's a comma, which the box for one accepts.
        form = self.make_form(QueryDict("sizes=&sizes=1,5"))
        self.assertEqual(list(form.errors), ["sizes"])

    @override_settings(USE_L10N=True, USE_THOUSAND_SEPARATOR=True)
    def test_localized_decimals(self):
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            weights = SimpleArrayField(
                forms.DecimalField(localize=True, widget=forms.NumberInput)
            )

        stored = {"weights": [Decimal("1234.567")]}
        with translation.override("de"):
            form = Form(initial=stored)
            replace_widgets(form)
            self.assertIn('value="1.234,567"', str(form["weights"]))
            data = QueryDict("weights=&weights=1.234,567")
            form = Form(data, initial=stored)
            replace_widgets(form)
            self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data, stored)

    def test_all_items_in_one_value(self):
        # As the page's script sends them. See ArrayController.
        data = QueryDict(mutable=True)
        data["names"] = json.dumps(["a, b", 'say "c"', ""])
        data["sizes"] = "[4"
        form = self.make_form(data, initial={"names": ["a, b"]})
        self.assertEqual(form["names"].value(), ["a, b", 'say "c"'])
        self.assertEqual(list(form.errors), ["sizes"])

    def test_items_keep_their_line_breaks(self):
        for stored, sent, expected in [
            (["a\nb", "c\r\nd"], ["a\nb", "c\nd"], ["a\nb", "c\r\nd"]),
            # The same text twice.
            (["a\nb", "a\r\nb"], ["a\nb", "new", "a\nb"], ["a\nb", "new", "a\r\nb"]),
            # New ones, and new versions of old ones, get the kind the others have.
            (["a\nb"], ["a\nb", "a\nb", "c\nd"], ["a\nb", "a\nb", "c\nd"]),
            (["a\r\nb"], ["a\nc"], ["a\r\nc"]),
            (["a\nb", "c\r\nd"], ["a\nc", "c\nd"], ["a\r\nc", "c\r\nd"]),
            # Blanks around an item go, as before, and it's still the same one.
            (["a\nb\n", "c\r\nd"], ["a\nb\n", "c\nd"], ["a\nb", "c\r\nd"]),
            # Several typed in one box, beside one that's unchanged.
            (["a\nb\r\nc"], ["a\nb\nc", "x, y"], ["a\nb\r\nc", "x", "y"]),
        ]:
            apart = QueryDict(mutable=True)
            apart.setlist("names", ["", *(v.replace("\n", "\r\n") for v in sent)])
            joined = QueryDict(mutable=True)
            joined["names"] = json.dumps(sent)
            for data in (apart, joined):
                with self.subTest(stored=stored, data=data):
                    before = data.copy()
                    form = self.make_form(data, initial={"names": stored})
                    self.assertTrue(form.is_valid(), form.errors)
                    self.assertEqual(form.cleaned_data["names"], expected)
                    self.assertEqual(data, before)

    def test_blank_items_beside_mixed_line_breaks(self):
        # One that's stored stays, for the field to judge. Others are boxes left empty.
        widget = ArrayInput(forms.Textarea(), stored=["a\nb", "", None, "c\r\nd"])
        data = QueryDict(mutable=True)
        data.setlist("names", ["", "a\r\nb", "", "", "c\r\nd", ""])
        self.assertEqual(
            widget.value_from_datadict(data, {}, "names"), ["a\nb", "", "", "c\r\nd"]
        )

    def test_a_default_is_no_change(self):
        # Django compares a default that's worked out with a hidden box beside the field.
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            ips = SimpleArrayField(
                forms.CharField(), required=False, show_hidden_initial=True
            )

        for start in ([], ["a, b", "[c]"]):
            with self.subTest(start):
                form = Form(initial={"ips": start})
                replace_widgets(form)
                hidden = re.search(r"<input[^>]*initial-ips[^>]*>", str(form["ips"]))[0]
                value = re.search(r'value="([^"]*)"', hidden)
                sent = QueryDict(mutable=True)
                sent["initial-ips"] = unescape(value[1]) if value else ""
                sent.setlist("ips", ["", *start])
                again = Form(sent, initial={"ips": start})
                replace_widgets(again)
                self.assertTrue(again.is_valid(), again.errors)
                self.assertFalse(again.has_changed())
                sent.setlist("ips", ["", *start, "new"])
                again = Form(sent, initial={"ips": start})
                replace_widgets(again)
                self.assertEqual(again.changed_data, ["ips"])

    def test_a_widget_of_the_project(self):
        from django.contrib.postgres.forms import SimpleArrayField

        class Mine(forms.TextInput):
            pass

        class Form(forms.Form):
            names = SimpleArrayField(forms.CharField(), widget=Mine)

        form = Form()
        replace_widgets(form)
        self.assertIsInstance(form.fields["names"].widget, Mine)

    def test_emptied_and_invalid(self):
        form = self.make_form(QueryDict("names=&sizes=&sizes=x"))
        self.assertEqual(form["names"].value(), [])
        self.assertEqual(list(form.errors), ["sizes"])
        self.assertIn('value="x"', str(form["sizes"]))

    def test_a_choice_that_is_no_longer_offered(self):
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            rights = SimpleArrayField(
                forms.ChoiceField(choices=[("view", "View"), ("add", "Add")])
            )

        start = {"rights": ["view", "old", "add"]}
        form = Form(initial=start)
        replace_widgets(form)
        self.assertEqual(self.sent_by(form["rights"]), ["", "view", "old", "add"])
        # As in Django's admin, saving names it instead of leaving it out.
        data = QueryDict("rights=&rights=view&rights=old&rights=add")
        form = Form(data, initial=start)
        replace_widgets(form)
        self.assertIn("old", str(form.errors["rights"]))
        self.assertEqual(self.sent_by(form["rights"]), ["", "view", "old", "add"])
        form = Form(QueryDict("rights=&rights=view&rights=add"), initial=start)
        replace_widgets(form)
        self.assertTrue(form.is_valid(), form.errors)

    def test_stored_empty_items(self):
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            names = SimpleArrayField(forms.CharField(required=False))

        start = {"names": ["a", "", "b"]}
        for sent, expected in [
            ("names=&names=a&names=&names=b", ["a", "", "b"]),
            ("names=&names=a&names=&names=c&names=", ["a", "", "c"]),
            ("names=&names=a&names=b", ["a", "b"]),
            ("names=" + quote('["a", "", "b"]'), ["a", "", "b"]),
        ]:
            with self.subTest(sent):
                form = Form(QueryDict(sent), initial=start)
                replace_widgets(form)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["names"], expected)

    def test_lists_in_a_list(self):
        from django.contrib.postgres.forms import SimpleArrayField

        class Form(forms.Form):
            pairs = SimpleArrayField(SimpleArrayField(forms.CharField()), delimiter="|")

        start = {"pairs": [["a", "b"], ["c", "d"]]}
        form = Form(initial=start)
        replace_widgets(form)
        self.assertEqual(self.sent_by(form["pairs"]), ["", "a,b", "c,d"])
        form = Form(QueryDict("pairs=&pairs=a,b&pairs=c,d"), initial=start)
        replace_widgets(form)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data, start)

    def sent_by(self, bound_field):
        """What a browser sends for a field that nobody touched."""
        html = re.sub(r"(?s)<template.*?</template>", "", str(bound_field))
        found = re.findall(
            r'(?s)<input[^>]*value="([^"]*)"|<select.*?value="([^"]*)" selected', html
        )
        return [a or b for a, b in found]
