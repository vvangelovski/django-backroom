import base64
import gc
import html
import json
import re
from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time
from unittest import mock

from django import forms
from django.contrib import admin
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.admin.widgets import ForeignKeyRawIdWidget, ManyToManyRawIdWidget
from django.contrib.auth.models import Group, Permission, User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.template import engines
from django.template.response import TemplateResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path
from django.utils import timezone
from shop.admin import (
    CategoryAdmin,
    OrderAdmin,
    OrderLineInline,
    ProductAdmin,
    ShipperAdmin,
    SupplierAdmin,
)
from shop.models import Category, Customer, Order, OrderLine, Product, Shipper

from backroom import changes, compat, copies, site_urls
from backroom.checks import check_model_admins
from backroom.replacing import replace_widgets
from backroom.widgets import NumberInput, RawIdInput, RawIdListInput

from . import logged, since
from .test_views import AdminTestCase

# The smallest GIF there is.
PIXEL = base64.b64decode("R0lGODlhAQABAAAAACwAAAAAAQABAAACAkQBADs=")


class LazyUrls:
    """A URLconf built on first use, so a test can patch admin classes first."""

    def __init__(self):
        self.urlpatterns = [path("admin/", site_urls(admin.site, name="backroom"))]


def patch_admin(test, admin_class, **attributes):
    for name, value in attributes.items():
        patcher = mock.patch.object(admin_class, name, value, create=True)
        patcher.start()
        test.addCleanup(patcher.stop)
    override = override_settings(ROOT_URLCONF=LazyUrls())
    override.enable()
    test.addCleanup(override.disable)


class InlineTests(AdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.juice = Product.objects.create(
            name="Plum juice", category=cls.category, unit_price="3"
        )
        cls.customer = Customer.objects.create(company="Bistro Lumen")
        cls.order = Order.objects.create(customer=cls.customer)
        cls.line = OrderLine.objects.create(
            order=cls.order, product=cls.product, unit_price="4.50", quantity=2
        )
        cls.url = f"/admin/shop/order/{cls.order.pk}/change/"

    def data(self, *lines, initial=1, **extra):
        data = {
            "customer": self.customer.pk,
            "status": "open",
            "ordered": "2026-12-20",
            "lines-TOTAL_FORMS": len(lines),
            "lines-INITIAL_FORMS": initial,
            **extra,
        }
        for index, line in enumerate(lines):
            data.update(
                {f"lines-{index}-{name}": value for name, value in line.items()}
            )
        return data

    def existing(self, **changes):
        return {
            "id": self.line.pk,
            "order": self.order.pk,
            "product": self.product.pk,
            "unit_price": "4.50",
            "quantity": 2,
            "position": 0,
            **changes,
        }

    def new(self, **changes):
        return {
            "product": self.juice.pk,
            "unit_price": "3",
            "quantity": 5,
            "position": 0,
            **changes,
        }

    def test_page(self):
        response = self.client.get(self.url)
        self.assertOwnPage(response)
        self.assertContains(response, 'name="lines-0-quantity" value="2"')
        self.assertContains(response, "lines-__prefix__-quantity")
        self.assertContains(
            response, '<input type="hidden" name="lines-0-position" value="0"'
        )

    def test_add_change_and_delete_lines(self):
        response = self.client.post(
            self.url, self.data(self.existing(quantity=7), self.new())
        )
        self.assertRedirects(response, "/admin/shop/order/")
        self.assertEqual(
            list(self.order.lines.values_list("product__name", "quantity")),
            [("Mountain tea", 7), ("Plum juice", 5)],
        )
        message = LogEntry.objects.get().get_change_message()
        self.assertIn(f"Changed {logged('Quantity')} for order line", message)
        self.assertIn("Added order line", message)

        patch_admin(self, OrderLineInline, min_num=0)
        self.client.post(self.url, self.data(self.existing(DELETE="on")))
        self.assertEqual(self.order.lines.get().product, self.juice)

    def test_add_with_its_parent(self):
        self.client.post("/admin/shop/order/add/", self.data(self.new(), initial=0))
        self.assertEqual(Order.objects.latest("pk").lines.get().product, self.juice)

    def test_positions(self):
        other = OrderLine.objects.create(
            order=self.order, product=self.juice, unit_price="3", position=1
        )
        self.client.post(
            self.url,
            self.data(
                self.existing(position=2),
                self.new(id=other.pk, order=self.order.pk, position=1),
                initial=2,
            ),
        )
        self.assertEqual(list(self.order.lines.all()), [other, self.line])
        response = self.client.get(self.url)
        inline = response.context["below"][-1]
        self.assertEqual([i.original for i in inline.items], [other, self.line])

    def test_moved_lines_stay_put_after_an_error(self):
        other = OrderLine.objects.create(
            order=self.order, product=self.juice, unit_price="3", position=1
        )
        response = self.client.post(
            self.url,
            self.data(
                self.existing(position=2),
                self.new(id=other.pk, order=self.order.pk, position=1),
                initial=2,
                ordered="",
            ),
        )
        inline = response.context["below"][-1]
        self.assertEqual([i.original for i in inline.items], [other, self.line])

    def test_errors_change_nothing_and_name_the_row(self):
        response = self.client.post(
            self.url, self.data(self.existing(quantity="lots"), self.new())
        )
        self.assertOwnPage(response, status=422)
        self.assertContains(response, "Enter a whole number, with", status_code=422)
        self.assertEqual(self.order.lines.get().quantity, 2)

    def test_lines_someone_may_only_view(self):
        self.login_with("change_order", "view_orderline")
        response = self.client.get(self.url)
        self.assertNotContains(response, "lines-0-quantity")
        self.assertNotContains(response, "Add order line")
        self.assertContains(response, 'name="lines-0-id"')
        # Extra values are ignored.
        self.client.post(self.url, self.data(self.existing(quantity=9), self.new()))
        self.assertEqual(self.order.lines.get().quantity, 2)
        self.order.refresh_from_db()
        self.assertEqual(str(self.order.ordered), "2026-12-20")

    def test_lines_someone_may_view_and_delete(self):
        patch_admin(self, OrderLineInline, min_num=0)
        self.login_with("change_order", "view_orderline", "delete_orderline")
        self.assertContains(self.client.get(self.url), "lines-0-DELETE")
        line = {"id": self.line.pk, "order": self.order.pk}
        self.client.post(self.url, self.data(line))
        self.assertEqual(self.order.lines.count(), 1)
        self.client.post(self.url, self.data({**line, "DELETE": "on"}))
        self.assertEqual(self.order.lines.count(), 0)

    def test_lines_someone_may_only_add(self):
        self.login_with("change_order", "view_orderline", "add_orderline")
        self.assertContains(self.client.get(self.url), "Add order line")
        self.client.post(self.url, self.data(self.existing(quantity=9), self.new()))
        self.assertEqual(
            list(self.order.lines.values_list("quantity", flat=True)), [2, 5]
        )

    def test_no_access_to_lines(self):
        self.login_with("change_order")
        self.assertNotContains(self.client.get(self.url), "Order lines")

    def test_read_only_parent_locks_its_lines(self):
        self.login_with("view_order", "change_orderline", "add_orderline")
        response = self.client.get(self.url)
        self.assertNotContains(response, "lines-0-quantity")
        self.assertNotContains(response, "Add order line")
        response = self.client.post(self.url, self.data(self.existing(quantity=9)))
        self.assertEqual(response.status_code, 403)

    def test_stacked(self):
        class Stacked(admin.StackedInline):
            model = OrderLine
            extra = 0
            show_change_link = True

        patch_admin(self, OrderAdmin, inlines=[Stacked])
        response = self.client.get(self.url)
        self.assertOwnPage(response)
        self.assertContains(response, "2 × Mountain tea")
        self.assertContains(response, "br-item")

    def test_two_inlines_of_one_model(self):
        patch_admin(self, OrderAdmin, inlines=[OrderLineInline, OrderLineInline])
        response = self.client.get(self.url)
        self.assertContains(response, 'name="lines-2-TOTAL_FORMS"')


class FormFeatureTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/admin/shop/product/{self.product.pk}/change/"

    def test_tabs_and_collapsed_sections(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context["tabs"][0].label, "Description")
        self.assertContains(response, 'role="tab"', count=2)
        self.assertContains(response, '<details class="br-collapse">')

    def test_errors_mark_their_tab(self):
        response = self.client.post(self.url, self.product_data(unit_price="x"))
        self.assertEqual(
            [tab.has_errors for tab in response.context["tabs"]], [False, True]
        )

    def test_a_tab_says_how_many_mistakes_it_holds(self):
        data = self.product_data(unit_price="x", units_in_stock="y")
        response = self.client.post(self.url, data)
        self.assertEqual([tab.error_count for tab in response.context["tabs"]], [0, 2])
        self.assertContains(
            response,
            '<span class="br-count" aria-hidden="true">2</span>',
            status_code=422,
        )
        self.assertContains(response, "(2 mistakes)", count=1, status_code=422)
        self.assertNotContains(self.client.get(self.url), "br-count")

    def references(self, page):
        """What each ``aria-describedby`` names, and whether that's on the page."""
        names = " ".join(re.findall(r'aria-describedby="([^"]*)"', page)).split()
        return {name: f' id="{name}"' in page for name in names}

    @since(5, 2)
    def test_a_field_in_parts_names_its_mistake_and_help(self):
        field = Product._meta.get_field("offer_ends")
        with mock.patch.object(field, "help_text", "In the shop's own time."):
            data = self.product_data(offer_ends_0="nonsense", offer_ends_1="")
            page = self.client.post(self.url, data).text
        (group,) = re.findall(r'<div (role="group"[^>]*offer_ends[^>]*)>', page)
        self.assertIn(
            'aria-describedby="id_offer_ends_helptext id_offer_ends_error"', group
        )
        found = self.references(page)
        self.assertEqual([name for name, is_there in found.items() if not is_there], [])

    @since(5, 0)
    def test_help_in_a_table_of_rows_is_tied_to_its_box(self):
        field = OrderLine._meta.get_field("quantity")
        with mock.patch.object(field, "help_text", "Cases, not bottles."):
            page = self.client.get("/admin/shop/order/add/").text
        found = self.references(page)
        self.assertEqual(
            {name: found[name] for name in found if "quantity" in name},
            {
                "id_lines-0-quantity_helptext": True,
                "id_lines-__prefix__-quantity_helptext": True,
            },
        )

    def test_hidden_field_keeps_its_value(self):
        before = self.product.offer_ends
        response = self.client.post(
            self.url,
            self.product_data(
                discontinued="on", offer_ends_0="nonsense", offer_ends_1=""
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertTrue(self.product.discontinued)
        self.assertEqual(self.product.offer_ends, before)

    def test_hidden_state_is_rendered(self):
        self.assertContains(self.client.get(self.url), "data-show-when=")
        Product.objects.update(discontinued=True)
        rows = [
            row
            for tab in self.client.get(self.url).context["tabs"]
            for line in tab.lines
            for row in line
        ]
        self.assertEqual([r.name for r in rows if r.hidden], ["offer_ends"])

    def test_hidden_field_can_be_shown_after_an_error(self):
        response = self.client.post(
            self.url, self.product_data(discontinued="on", unit_price="x")
        )
        self.assertContains(response, 'name="offer_ends_0"', status_code=422)

    def test_condition_on_a_read_only_field(self):
        patch_admin(
            self, ProductAdmin, readonly_fields=["created", "status", "discontinued"]
        )
        rows = {
            row.name: row
            for tab in self.client.get(self.url).context["tabs"]
            for line in tab.lines
            for row in line
        }
        self.assertFalse(rows["offer_ends"].hidden)
        self.assertEqual(rows["offer_ends"].show_when, "")

    def test_save_as_new(self):
        response = self.client.post(
            self.url, self.product_data(name="Copy", _saveasnew="1")
        )
        copy = Product.objects.get(name="Copy")
        self.assertRedirects(response, f"/admin/shop/product/{copy.pk}/change/")
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Mountain tea")

    def test_failed_copy_can_only_be_saved_as_new(self):
        response = self.client.post(
            self.url, self.product_data(name="", _saveasnew="1")
        )
        self.assertContains(response, 'name="_saveasnew"', status_code=422)
        self.assertNotContains(response, 'name="_save"', status_code=422)

    def test_prepopulated_fields(self):
        self.assertContains(
            self.client.get("/admin/shop/category/add/"),
            'data-prepopulate="{&quot;from&quot;: [&quot;name&quot;]',
        )

    def test_rich_text(self):
        response = self.client.get(self.url)
        self.assertContains(response, "<trix-editor")
        self.assertContains(response, "backroom/vendor/trix.js")
        self.client.post(self.url, self.product_data(description="<div>Hi</div>"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.description, "<div>Hi</div>")

    def test_clearing_a_file(self):
        Product.objects.update(image="products/tea.png")
        self.assertContains(self.client.get(self.url), 'name="image-clear"')
        self.client.post(self.url, self.product_data(**{"image-clear": "on"}))
        self.product.refresh_from_db()
        self.assertFalse(self.product.image)

    def test_raw_ids(self):
        patch_admin(
            self,
            ProductAdmin,
            raw_id_fields=["supplier", "tags"],
            autocomplete_fields=[],
            filter_horizontal=[],
        )
        response = self.client.get(self.url)
        self.assertOwnPage(response)
        link = f'/admin/shop/supplier/{self.product.supplier_id}/change/">'
        self.assertContains(response, f"{link}Harbour &lt;&amp; Pine&gt;</a>")
        with mock.patch.object(SupplierAdmin, "has_view_or_change_permission") as may:
            may.return_value = False
            response = self.client.get(self.url)
        self.assertContains(response, "Harbour &lt;&amp; Pine&gt;</span>")
        self.assertContains(response, "/admin/shop/supplier/?_popup=1&amp;_to_field=id")
        tags = f"{self.tag.pk}, {self.other_tag.pk}"
        response = self.client.post(self.url, self.product_data(tags=tags))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.product.tags.count(), 2)
        response = self.client.post(self.url, self.product_data(tags="1,x"))
        self.assertOwnPage(response, status=422)

    def test_raw_id_boxes_of_the_projects_own(self):
        class Drafts(ForeignKeyRawIdWidget):
            def url_parameters(self):
                return {**super().url_parameters(), "status": "draft"}

            def value_from_datadict(self, data, files, name):
                return (data.get(name) or "").replace("#", "")

        class Drawn(ForeignKeyRawIdWidget):
            template_name = "mine.html"

        class Several(ManyToManyRawIdWidget):
            pass

        class StandIn:  # For a box that isn't for a relation at all.
            model, limit_choices_to = Product, {}

        class NoRelation(ForeignKeyRawIdWidget):
            def url_parameters(self):
                return self.base_url_parameters()

        supplier = Product._meta.get_field("supplier").remote_field
        tags = Product._meta.get_field("tags").remote_field

        class Form(forms.Form):
            one = forms.CharField(widget=Drafts(supplier, admin.site))
            many = forms.CharField(widget=Several(tags, admin.site))
            other = forms.CharField(widget=NoRelation(StandIn, admin.site))
            drawn = forms.CharField(widget=Drawn(supplier, admin.site))

        form = Form({"one": "#5", "many": "1,2", "other": str(self.product.pk)})
        replace_widgets(form)
        fields = form.fields
        self.assertIsInstance(fields["one"].widget, RawIdInput)
        self.assertIsInstance(fields["many"].widget, RawIdListInput)
        self.assertIsInstance(fields["drawn"].widget, Drawn)
        page = str(form["one"])
        self.assertIn('value="5"', page)
        self.assertRegex(page, r'href="[^"]*/shop/supplier/\?[^"]*status=draft')
        self.assertRegex(page, r'href="[^"]*/shop/supplier/\?[^"]*_popup=1')
        self.assertEqual(form["many"].value(), ["1", "2"])
        self.assertIn('value="1,2"', str(form["many"]))
        self.assertIn(str(self.product), str(form["other"]))

    def test_raw_id_list_reads_nothing_as_empty(self):
        widget = RawIdListInput(Product._meta.get_field("tags").remote_field, None)
        self.assertEqual(widget.value_from_datadict({"tags": ""}, {}, "tags"), [])

    def test_autocomplete_page_holds_only_the_chosen_option(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Harbour &lt;&amp; Pine&gt;</option>", count=1)
        response = self.client.post(self.url, self.product_data(supplier="x"))
        self.assertOwnPage(response, status=422)

    def test_every_built_in_widget_is_replaced(self):
        built_in = {
            widget
            for name, widget in vars(compat.admin_widgets).items()
            if isinstance(widget, type)
            and widget.__module__ == "django.contrib.admin.widgets"
            and hasattr(widget, "render")
        }
        from backroom.replacing import REPLACEMENTS

        self.assertEqual(
            {w.__name__ for w in built_in - set(REPLACEMENTS)},
            {"RelatedFieldWidgetWrapper"},
        )


class LinkAndButtonTests(AdminTestCase):
    def test_links_and_buttons_of_the_projects_own(self):
        shipper = Shipper.objects.create(name="Post", phone="1")

        def response_change(model_admin, request, obj):
            return HttpResponse(f"Printing {obj}")

        with mock.patch.multiple(
            ShipperAdmin,
            get_list_links=lambda *args: [("Price list", "/prices.pdf")],
            get_object_links=lambda *args: [
                ("Contract", "/contract.pdf"),
                (
                    "Reject",
                    "/no/",
                    {"class": "br-button-danger-quiet", "target": "_blank"},
                ),
                ("Merge", f"/admin/shop/shipper/{shipper.pk}/merge/"),
            ],
            get_object_buttons=lambda *args: [("_print", "Save and print")],
            response_change=response_change,
            create=True,
        ):
            page = self.client.get("/admin/shop/shipper/")
            link = '<a href="/prices.pdf" class="br-button">Price list</a>'
            self.assertContains(page, link, html=True)
            url = f"/admin/shop/shipper/{shipper.pk}/change/"
            page = self.client.get(f"{url}?_changelist_filters=q%3DPost")
            merge = f"{shipper.pk}/merge/?_changelist_filters=q%3DPost"
            self.assertContains(page, merge)
            self.assertContains(page, '<a href="/contract.pdf">Contract</a>', html=True)
            reject = '<a href="/no/" class="br-button-danger-quiet" target="_blank">Reject</a>'
            self.assertContains(page, reject, html=True)
            self.assertContains(page, 'name="_print"')
            data = {"name": shipper.name, "phone": shipper.phone, "_print": "1"}
            self.assertContains(self.client.post(url, data), "Printing")
            page = self.client.get("/admin/shop/shipper/add/")
            self.assertNotContains(page, "_print")


class PopupTests(AdminTestCase):
    def test_form(self):
        response = self.client.get("/admin/shop/supplier/add/?_popup=1&_to_field=id")
        self.assertOwnPage(response)
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertNotContains(response, "<aside")
        self.assertContains(response, 'name="_popup" value="1"')
        self.assertNotContains(response, "_addanother")
        normal = self.client.get("/admin/shop/supplier/add/")
        self.assertEqual(normal.headers["X-Frame-Options"], "DENY")

    def response_data(self, response):
        self.assertTemplateUsed(response, "backroom/popup_response.html")
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
        return json.loads(response.context["popup_response_data"])

    def test_add_change_and_delete(self):
        popup = {"_popup": "1", "_to_field": "id"}
        response = self.client.post(
            "/admin/shop/shipper/add/", {"name": "</script>Fast", **popup}
        )
        shipper = Shipper.objects.get()
        self.assertNotContains(response, "</script>Fast")
        self.assertEqual(
            self.response_data(response),
            {"value": str(shipper.pk), "obj": "</script>Fast"},
        )
        url = f"/admin/shop/shipper/{shipper.pk}"
        response = self.client.post(f"{url}/change/", {"name": "Slow", **popup})
        self.assertEqual(self.response_data(response)["obj"], "Slow")
        response = self.client.post(f"{url}/delete/", {"post": "yes", **popup})
        self.assertEqual(
            self.response_data(response),
            {"action": "delete", "value": str(shipper.pk)},
        )
        self.assertFalse(Shipper.objects.exists())

    def test_list(self):
        response = self.client.get("/admin/shop/supplier/?_popup=1&_to_field=id&q=pine")
        self.assertOwnPage(response)
        self.assertContains(response, f'data-br-pick-value-param="{self.supplier.pk}"')
        self.assertContains(response, 'name="_popup" value="1"')

    def test_other_fields_cannot_be_probed(self):
        response = self.client.get("/admin/auth/user/add/?_popup=1&_to_field=password")
        self.assertEqual(response.status_code, 400)


class ShopTests(AdminTestCase):
    """What the example says about its own data."""

    def test_an_order_for_more_than_there_is(self):
        Product.objects.update(units_in_stock=2, status="published")
        customer = Customer.objects.create(company="Bistro Lumen")
        data = {"customer": customer.pk, "status": "open", "ordered": "2026-12-01"}
        lines = {"TOTAL_FORMS": 1, "INITIAL_FORMS": 0, "0-product": self.product.pk}
        lines.update({"0-unit_price": "1", "0-quantity": 5, "0-position": 0})
        data.update({f"lines-{name}": value for name, value in lines.items()})
        page = self.client.post("/admin/shop/order/add/", data, follow=True)
        self.assertContains(page, "in stock, for 5 on this order.")

    def test_an_offer_that_is_over(self):
        address = f"/admin/shop/product/{self.product.pk}/change/"
        data = self.product_data(offer_ends_0="2020-01-01")
        self.assertContains(
            self.client.post(address, data, follow=True), "is over already"
        )

    def test_move_to_a_category(self):
        other = Category.objects.create(name="Tea", slug="tea")
        ticked = {"action": f"move_to_{other.pk}", "_selected_action": self.product.pk}
        page = self.client.post("/admin/shop/product/", ticked, follow=True)
        self.assertContains(page, "1 moved to Tea.")
        self.login_with("view_product")
        page = self.client.get("/admin/shop/product/")
        self.assertNotContains(page, "Move to Tea")


class DeleteAndHistoryTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/admin/shop/product/{self.product.pk}/delete/"

    def test_delete(self):
        self.assertOwnPage(self.client.get(self.url))
        # As in Django, a request without anything in it is only asked to confirm.
        self.assertContains(self.client.post(self.url), "Yes, delete")
        response = self.client.post(self.url, {"post": "yes"})
        self.assertRedirects(response, "/admin/shop/product/")
        self.assertFalse(Product.objects.exists())
        self.assertEqual(LogEntry.objects.get().action_flag, DELETION)

    def test_protected(self):
        url = f"/admin/shop/category/{self.category.pk}/delete/"
        self.assertContains(self.client.get(url), "still use it")
        self.assertEqual(self.client.post(url).status_code, 422)
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        OrderLine.objects.create(order=order, product=self.product, unit_price=1)
        response = self.client.get(self.url)
        self.assertContains(response, f"Order: Order {order.pk}</a> (Order line:")
        self.assertTrue(Category.objects.exists())

    def test_permissions(self):
        self.login_with("change_product")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        page = self.client.get(self.url.replace("delete", "change"))
        self.assertNotContains(page, "/delete/")

    def test_lacking_permission_on_related_objects(self):
        order = Order.objects.create(
            customer=Customer.objects.create(company="Bistro Lumen")
        )
        OrderLine.objects.create(order=order, product=self.product, unit_price=1)
        # Only related objects with an admin of their own are checked.
        admin.site.register(OrderLine)
        self.addCleanup(admin.site.unregister, OrderLine)
        patch_admin(self, OrderAdmin)
        self.login_with("delete_order")
        url = f"/admin/shop/order/{order.pk}/delete/"
        self.assertContains(self.client.get(url), "order line")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(Order.objects.exists())

    def test_missing_object(self):
        response = self.client.get("/admin/shop/product/999/delete/", follow=True)
        self.assertContains(response, "doesn’t exist")

    def test_history(self):
        change = self.url.replace("delete", "change")
        self.client.post(change, self.product_data())
        response = self.client.get(self.url.replace("delete", "history"))
        self.assertOwnPage(response)
        self.assertContains(response, f"Changed {logged('Name')}")
        self.assertContains(response, "<del>Mountain tea</del>")
        self.assertContains(response, "Plum juice</ins>")
        self.assertContains(response, "Category", 0)
        # Only for fields this user can see.
        patch_admin(self, ProductAdmin, fieldsets=[(None, {"fields": ["status"]})])
        response = self.client.get(self.url.replace("delete", "history"))
        self.assertContains(response, f"Changed {logged('Name')}")
        self.assertNotContains(response, "<del>")

    def test_history_of_order_lines(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        line = OrderLine.objects.create(
            order=order, product=self.product, unit_price=1, quantity=4
        )
        self.client.post(
            f"/admin/shop/order/{order.pk}/change/",
            {
                "customer": order.customer_id,
                "status": "open",
                "ordered": order.ordered,
                "lines-TOTAL_FORMS": 1,
                "lines-INITIAL_FORMS": 1,
                "lines-0-id": line.pk,
                "lines-0-order": order.pk,
                "lines-0-product": self.product.pk,
                "lines-0-unit_price": "1",
                "lines-0-quantity": "6",
                "lines-0-position": "0",
            },
        )
        response = self.client.get(f"/admin/shop/order/{order.pk}/history/")
        self.assertContains(response, "6 × Mountain tea, Quantity: <del>4</del>")

    def test_history_is_for_those_who_may_see_it(self):
        self.login_with("view_category")
        response = self.client.get(self.url.replace("delete", "history"))
        self.assertEqual(response.status_code, 403)


class UserTests(AdminTestCase):
    def test_adding_users_needs_the_change_permission(self):
        """Otherwise someone could create a superuser and log in as them."""
        self.login_with("add_user", "view_user")
        self.assertEqual(self.client.get("/admin/auth/user/add/").status_code, 403)
        data = {"username": "sneaky", "password1": "pw", "password2": "pw"}
        response = self.client.post("/admin/auth/user/add/", data)
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.client.get("/admin/auth/user/"), "Add user")

    def test_add_user(self):
        response = self.client.get("/admin/auth/user/add/")
        self.assertOwnPage(response)
        data = {
            "username": "ana",
            "usable_password": "true",
            "password1": "correct horse",
            "password2": "correct horse",
        }
        self.client.post("/admin/auth/user/add/", data)
        self.assertTrue(
            User.objects.get(username="ana").check_password("correct horse")
        )

    def test_deleting_yourself_from_the_list(self):
        data = {
            "action": "delete_selected",
            "_selected_action": self.superuser.pk,
            "post": "yes",
        }
        response = self.client.post("/admin/auth/user/", data)
        self.assertContains(response, "Delete my own account")
        self.assertTrue(User.objects.filter(pk=self.superuser.pk).exists())
        self.client.post("/admin/auth/user/", {**data, "_lockout": "1"})
        self.assertFalse(User.objects.filter(pk=self.superuser.pk).exists())

    @since(5, 1)
    def test_add_user_without_a_password(self):
        data = {"username": "sso", "usable_password": "false", "password1": "x"}
        response = self.client.post("/admin/auth/user/add/", data)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.get(username="sso").has_usable_password())

    def test_set_someones_password(self):
        user = User.objects.create_user("ana", password="old")
        url = f"/admin/auth/user/{user.pk}/password/"
        self.assertOwnPage(self.client.get(url))
        data = {"usable_password": "true", "password1": "a b", "password2": "a c"}
        response = self.client.post(url, {**data, "unset-password": "1"})
        self.assertContains(response, "t match")
        data["password1"] = data["password2"] = "correct horse"
        response = self.client.post(url, {**data, "unset-password": "1"})
        self.assertRedirects(response, f"/admin/auth/user/{user.pk}/change/")
        user.refresh_from_db()
        self.assertTrue(user.check_password("correct horse"))

    def test_change_own_password(self):
        url = "/admin/password_change/"
        self.assertOwnPage(self.client.get(url))
        data = {
            "old_password": "nope",
            "new_password1": "correct horse",
            "new_password2": "correct horse",
        }
        self.assertOwnPage(self.client.post(url, data), status=422)
        self.assertRedirects(
            self.client.post(url, {**data, "old_password": "pw"}), "/admin/"
        )
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.check_password("correct horse"))

    def test_group_permissions_use_our_picker(self):
        response = self.client.get("/admin/auth/group/add/")
        self.assertContains(response, 'data-controller="br-picker"')
        self.client.post(
            "/admin/auth/group/add/", {"name": "Staff", "permissions": [1, 2]}
        )
        self.assertEqual(Group.objects.get().permissions.count(), 2)


class CustomPageTests(AdminTestCase):
    def test_pages_from_get_urls(self):
        def get_urls(model_admin):
            def report(request):
                template = engines["django"].from_string(
                    "{% extends 'backroom/base.html' %}{% block content %}"
                    "{{ opts.model_name }} report{% endblock %}"
                )
                return TemplateResponse(request, template, {"title": "Report"})

            return [
                path(
                    "report/",
                    model_admin.admin_site.admin_view(report),
                    name="category_report",
                ),
                path(
                    "<path:object_id>/print/",
                    lambda r, object_id: HttpResponse(object_id),
                ),
                *admin.ModelAdmin.get_urls(model_admin),
            ]

        patch_admin(self, CategoryAdmin, get_urls=get_urls)
        response = self.client.get("/admin/shop/category/report/")
        self.assertContains(response, "category report")
        self.assertContains(response, "<aside")
        self.assertContains(self.client.get("/admin/shop/category/7/print/"), "7")
        self.assertOwnPage(self.client.get("/admin/shop/category/add/"))
        self.client.logout()
        self.assertEqual(
            self.client.get("/admin/shop/category/report/").status_code, 302
        )

    def test_view_on_site(self):
        with mock.patch.object(
            Category, "get_absolute_url", lambda self: f"/c/{self.pk}/", create=True
        ):
            page = self.client.get(f"/admin/shop/category/{self.category.pk}/change/")
            link = page.context["site_object_url"]
            self.assertTrue(link.startswith("/admin/r/"))
            response = self.client.get(link)
            self.assertTrue(response.url.endswith(f"/c/{self.category.pk}/"))


class ConflictTests(AdminTestCase):
    """Two people with the same form open."""

    def setUp(self):
        super().setUp()
        self.url = f"/admin/shop/product/{self.product.pk}/change/"
        self.opened = self.client.get(self.url).context["opened"]

    def save(self, **changes):
        return self.client.post(
            self.url, {"_opened": self.opened, **self.product_data(**changes)}
        )

    def test_nothing_changed_meanwhile(self):
        self.assertEqual(self.save(name="New").status_code, 302)

    def test_asks_before_undoing_someone_elses_change(self):
        Product.objects.update(units_in_stock=77)
        response = self.save(name="New", units_in_stock=4)
        self.assertContains(response, "Someone changed this", status_code=422)
        self.assertContains(response, "Units in stock: 77", status_code=422)
        self.product.refresh_from_db()
        self.assertEqual(self.product.units_in_stock, 77)
        # Saving what's on that page is a decision.
        self.opened = response.context["opened"]
        self.assertEqual(self.save(name="New", units_in_stock=4).status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.units_in_stock, 4)

    def test_a_box_that_only_the_form_has(self):
        class OwnBoxes(ProductAdmin.form):
            shelves = forms.CharField(required=False, initial="A1")
            send_email = forms.BooleanField(required=False)

        patch_admin(self, ProductAdmin, form=OwnBoxes)
        Product.objects.update(units_in_stock=77)
        mine = {"name": "New", "units_in_stock": 3, "shelves": "B2"}
        self.assertEqual(self.save(**mine).status_code, 302)
        page = self.client.get(self.url)
        self.assertContains(page, "Units in stock: 77. Check these too")
        self.assertContains(page, "be noticed: Shelves")
        self.assertNotContains(page, "Shelves, Send")

    def test_change_that_saving_would_keep(self):
        Product.objects.update(units_in_stock=77)
        self.assertEqual(self.save(units_in_stock=77).status_code, 302)

    def test_is_remembered_through_an_error(self):
        Product.objects.update(units_in_stock=77)
        response = self.save(units_in_stock=4, unit_price="x")
        self.assertNotContains(response, "Someone changed", status_code=422)
        self.opened = response.context["opened"]
        self.assertContains(
            self.save(units_in_stock=4), "Someone changed", status_code=422
        )

    def test_tags(self):
        self.product.tags.clear()
        response = self.save(tags=[self.other_tag.pk])
        self.assertContains(response, "Someone changed", status_code=422)

    def test_inline_rows(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        line = OrderLine.objects.create(
            order=order, product=self.product, unit_price=1, quantity=1
        )
        url = f"/admin/shop/order/{order.pk}/change/"
        data = {
            "_opened": self.client.get(url).context["opened"],
            "customer": order.customer_id,
            "status": "open",
            "ordered": order.ordered,
            "lines-TOTAL_FORMS": 1,
            "lines-INITIAL_FORMS": 1,
            "lines-0-id": line.pk,
            "lines-0-order": order.pk,
            "lines-0-product": self.product.pk,
            "lines-0-unit_price": "1.00",
            "lines-0-quantity": 2,
            "lines-0-position": 0,
        }
        OrderLine.objects.update(quantity=9)
        response = self.client.post(url, data)
        self.assertContains(response, "Someone changed", status_code=422)
        self.assertContains(response, "Order line 9 × Mountain tea", status_code=422)
        self.assertContains(response, "Quantity 9", status_code=422)

    def test_changes_to_different_fields(self):
        Product.objects.update(units_in_stock=77, supplier=None)
        self.product.tags.add(self.other_tag)
        mine = {
            "name": "Mountain tea",
            "supplier": self.supplier.pk,
            "unit_price": "9.90",
            "units_in_stock": 3,
            "tags": [self.tag.pk],
        }
        self.assertEqual(self.save(**mine).status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(str(self.product.unit_price), "9.90")
        self.assertEqual(self.product.units_in_stock, 77)
        self.assertIsNone(self.product.supplier)
        self.assertEqual(self.product.tags.count(), 2)
        history = self.client.get(self.url.replace("change", "history"))
        # Told once that it was kept, but not as a change of this user's.
        self.assertContains(history, "theirs kept:", 1)
        self.assertContains(history, "Units in stock: 77", 1)
        self.assertNotContains(history, "<li>Units in stock")

    def test_someone_who_only_logged_in(self):
        user = User.objects.get(username="root")
        url = f"/admin/auth/user/{user.pk}/change/"
        page = self.client.get(url)
        data = {
            name: value
            for name, value in page.context["form"].initial.items()
            if isinstance(value, (str, bool)) and value
        }
        for name in ("date_joined", "last_login"):
            when = timezone.localtime(getattr(user, name))
            data[f"{name}_0"] = f"{when:%Y-%m-%d}"
            data[f"{name}_1"] = f"{when:%H:%M:%S}"
        User.objects.update(last_login=timezone.now() + timedelta(hours=1))
        data.update(_opened=page.context["opened"], first_name="Ana")
        page = self.client.post(url, data, follow=True)
        self.assertContains(page, "changed successfully")
        self.assertNotContains(page, "Someone else changed")

    def test_saving_again_keeps_what_the_user_never_touched(self):
        Product.objects.update(units_in_stock=77, name="Theirs")
        mine = {"name": "Mine", "units_in_stock": 3}
        response = self.save(**mine)
        labels = [label for label, _value in response.context["conflicts"]]
        self.assertEqual(labels, ["name"])
        self.assertContains(response, 'value="77"', status_code=422)
        self.assertContains(response, 'value="Mine"', status_code=422)

    def test_buttons_for_an_object_that_changed(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        url = f"/admin/shop/order/{order.pk}/change/"
        opened = self.client.get(url).context["opened"]
        action = f"/admin/shop/order/object-action/mark_shipped/{order.pk}/"
        Order.objects.update(ordered="2020-01-01")
        response = self.client.post(action, {"_opened": opened}, follow=True)
        self.assertContains(response, "was changed since you opened this page")
        order.refresh_from_db()
        self.assertEqual(order.status, "open")
        self.client.post(action, {"_opened": response.context["opened"]})
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")

        order.status = "open"
        order.save()
        page = self.client.get("/admin/shop/order/").content.decode()
        found = re.search(rf'formaction="([^"]*mark_shipped/{order.pk}/[^"]*)"', page)
        action = html.unescape(found[1])
        Order.objects.update(ordered="2021-01-01")
        response = self.client.post(action, follow=True)
        self.assertContains(response, "was changed since you opened this page")
        order.refresh_from_db()
        self.assertEqual(order.status, "open")

    def test_malformed(self):
        for opened in ("", "{", "[]", '{"name": 1}'):
            self.opened = opened
            self.assertIn(self.save().status_code, (302, 422))


class RowConflictTests(AdminTestCase):
    """Two people with the same order open."""

    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(customer=Customer.objects.create(company="B"))
        self.lines = [
            OrderLine.objects.create(
                order=self.order,
                product=Product.objects.create(
                    name=f"P{n}", category=self.category, unit_price=1
                ),
                unit_price=1,
                quantity=n + 1,
                position=n,
            )
            for n in range(3)
        ]
        self.url = f"/admin/shop/order/{self.order.pk}/change/"
        self.opened = self.client.get(self.url).context["opened"]
        self.data = {
            "customer": self.order.customer_id,
            "status": "open",
            "ordered": self.order.ordered,
            "lines-TOTAL_FORMS": 3,
            "lines-INITIAL_FORMS": 3,
        }
        for n, line in enumerate(self.lines):
            self.data.update(
                {
                    f"lines-{n}-id": line.pk,
                    f"lines-{n}-order": self.order.pk,
                    f"lines-{n}-product": line.product_id,
                    f"lines-{n}-unit_price": "1.00",
                    f"lines-{n}-quantity": n + 1,
                    f"lines-{n}-position": n,
                }
            )

    def save(self, **changes):
        data = {**self.data, "_opened": self.opened}
        data.update({f"lines-{key}": value for key, value in changes.items()})
        return self.client.post(self.url, data)

    def rows(self):
        return list(self.order.lines.values_list("product__name", "quantity"))

    def test_different_rows(self):
        self.order.lines.filter(position=2).update(quantity=30)
        self.assertEqual(self.save(**{"0-quantity": 10}).status_code, 302)
        self.assertEqual(self.rows(), [("P0", 10), ("P1", 2), ("P2", 30)])

    def test_different_fields_of_a_row(self):
        self.order.lines.filter(position=0).update(unit_price=5)
        self.assertEqual(self.save(**{"0-quantity": 10}).status_code, 302)
        line = self.order.lines.first()
        self.assertEqual((line.unit_price, line.quantity), (5, 10))
        page = self.client.get(self.url)
        self.assertContains(page, "Order line 10 × P0, Unit price: 5")

    def test_an_added_row(self):
        self.lines[0].pk, self.lines[0].product = None, self.product
        self.lines[0].save()
        self.assertEqual(self.save(**{"0-quantity": 10}).status_code, 302)
        self.assertEqual(self.order.lines.count(), 4)

    def test_only_rows_that_both_changed_are_named(self):
        self.order.lines.filter(position__gt=0).update(quantity=30)
        response = self.save(**{"0-quantity": 10, "1-quantity": 20})
        ((label, value),) = response.context["conflicts"]
        self.assertEqual(label, "Order line 30 × P1")
        self.assertEqual(value.content, "Quantity 30")
        self.opened = response.context["opened"]
        self.assertContains(response, 'value="30"', status_code=422)
        self.assertEqual(
            self.save(**{"0-quantity": 10, "1-quantity": 20}).status_code, 302
        )

    def test_order(self):
        moved = {"0-position": 1, "1-position": 0}
        for line, position in zip(self.lines, [2, 1, 0]):
            OrderLine.objects.filter(pk=line.pk).update(position=position)
        self.assertEqual(self.save(**{"0-quantity": 10}).status_code, 302)
        self.assertEqual(self.rows(), [("P2", 3), ("P1", 2), ("P0", 10)])
        response = self.save(**moved)
        ((label, value),) = response.context["conflicts"]
        self.assertEqual((label, value.content), ("order lines", "in another order"))

    def test_order_is_moved_as_a_whole(self):
        # Moving rows numbers them from 1, so a row can keep the number it had.
        for line, position in zip(self.lines, [0, 2, 1]):
            OrderLine.objects.filter(pk=line.pk).update(position=position)
        moved = {"0-position": 2, "1-position": 1, "2-position": 3}
        response = self.save(**moved)
        self.assertEqual(response.status_code, 422)
        self.opened = response.context["opened"]
        items = response.context["below"][-1].items
        self.assertEqual(
            [item.form["position"].value() for item in items], ["1", "2", "3"]
        )
        self.assertEqual(self.save(**moved).status_code, 302)
        self.assertEqual(self.rows(), [("P1", 2), ("P0", 1), ("P2", 3)])

    def test_a_deleted_row(self):
        self.lines[1].delete()
        self.assertEqual(self.save(**{"2-quantity": 30}).status_code, 302)
        self.assertEqual(self.rows(), [("P0", 1), ("P2", 30)])

    def test_a_deleted_row_that_was_changed(self):
        self.lines[1].delete()
        response = self.save(**{"1-quantity": 20, "2-quantity": 30})
        self.assertContains(response, "Order line 2: deleted", status_code=422)
        self.assertEqual(self.rows(), [("P0", 1), ("P2", 3)])
        formset = response.context["below"][-1].formset
        self.assertEqual(formset.initial_form_count(), 2)
        self.assertEqual(formset.forms[1]["quantity"].value(), "30")

    def test_deleting_a_row_that_someone_changed(self):
        self.order.lines.filter(position=0).update(quantity=10)
        response = self.save(**{"0-DELETE": "on"})
        self.assertContains(response, "Quantity 10", status_code=422)
        self.assertEqual(self.order.lines.count(), 3)

    def test_rights_that_were_taken_away(self):
        for codenames in ((), ("view_orderline",), ("change_orderline",)):
            with self.subTest(codenames=codenames):
                User.objects.filter(username="limited").delete()
                self.login_with(
                    "view_order",
                    "change_order",
                    "view_orderline",
                    "change_orderline",
                    "add_orderline",
                )
                self.opened = self.client.get(self.url).context["opened"]
                user = User.objects.get(username="limited")
                user.user_permissions.set(
                    Permission.objects.filter(
                        codename__in=["view_order", "change_order", *codenames]
                    )
                )
                more = {}
                if codenames == ("change_orderline",):
                    more = {
                        "TOTAL_FORMS": 4,
                        "3-product": self.product.pk,
                        "3-unit_price": 1,
                        "3-quantity": 1,
                        "3-order": self.order.pk,
                    }
                response = self.save(**{"0-quantity": 10, **more})
                self.assertContains(response, "any more: Order lines", status_code=422)
                self.assertEqual(self.rows()[0], ("P0", 1))
                # The page now has no boxes for them.
                data = {k: v for k, v in self.data.items() if "lines" not in k}
                data.update({"lines-TOTAL_FORMS": 3, "lines-INITIAL_FORMS": 3})
                for n, line in enumerate(self.lines):
                    data[f"lines-{n}-id"] = line.pk
                    data[f"lines-{n}-order"] = self.order.pk
                if codenames != ("change_orderline",):
                    data["_opened"] = response.context["opened"]
                    response = self.client.post(self.url, data)
                    self.assertRedirects(response, "/admin/shop/order/")


class CheckTests(SimpleTestCase):
    def setUp(self):
        # Sites that other tests made count until they're collected.
        gc.collect()

    def ids(self, admin_class, **attributes):
        with mock.patch.multiple(admin_class, create=True, **attributes):
            return [problem.id for problem in check_model_admins(None)]

    def test_clean_project(self):
        self.assertEqual(check_model_admins(None), [])

    def test_customisations_without_effect(self):
        self.assertEqual(
            self.ids(CategoryAdmin, popup_response_template="x.html"),
            ["backroom.W002"],
        )

    def test_mistyped_options(self):
        self.assertEqual(
            self.ids(CategoryAdmin, conditional_fields={"slug": "name == 1"}),
            ["backroom.E004"],
        )
        self.assertEqual(
            self.ids(OrderLineInline, fields=["product"]), ["backroom.E005"]
        )
        together = [("product", "position"), "quantity"]
        self.assertEqual(self.ids(OrderLineInline, fields=together), [])


class StaffFindingsTests(AdminTestCase):
    def test_numbers_as_people_write_them(self):
        widget = NumberInput()
        for typed, read in {
            "1 250": "1250",
            "1\u202f250,50": "1250.50",
            "€ 12.50": "12.50",
            "12,50 €": "12.50",
            "7 8": "7 8",
            "12 50": "12 50",
        }.items():
            with self.subTest(typed):
                value = widget.value_from_datadict({"n": typed}, {}, "n")
                self.assertEqual(value, read)
                # It comes back the way it was typed.
                self.assertEqual(widget.format_value(value), typed)

    def test_a_huge_text_is_no_number_and_takes_no_time(self):
        before = process_time()
        for text in ("$" * 200_000, "$ " * 100_000 + "1", " 1" * 100_000):
            self.assertEqual(NumberInput.normalize(text), text.strip())
        self.assertLess(process_time() - before, 1)

    def test_history_in_local_time(self):
        old = datetime(2027, 1, 1, 0, 15, tzinfo=datetime_timezone(timedelta(hours=1)))
        with timezone.override("Europe/Skopje"):
            text = changes.as_text(
                forms.DateTimeField(), old.astimezone(datetime_timezone.utc)
            )
        self.assertIn("12:15", text)

    def test_pages_people_may_not_see(self):
        self.login_with("view_product")
        response = self.client.get("/admin/shop/order/")
        self.assertOwnPage(response, status=403)
        self.assertContains(response, "have permission for this", status_code=403)
        self.assertContains(response, "/admin/shop/product/", status_code=403)

    def test_popup_after_the_login_expired(self):
        self.client.logout()
        response = self.client.get("/admin/shop/product/?_popup=1")
        self.assertContains(response, "Log in in a new tab", status_code=403)
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")

    """From trying out everyday work in the example shop."""

    def test_prices_with_a_comma(self):
        url = f"/admin/shop/product/{self.product.pk}/change/"
        for typed, stored in [
            ("12,50", "12.50"),
            ("1.250,50", "1250.50"),
            ("1,250.50", "1250.50"),
            ("1 250,5", "1250.50"),
        ]:
            with self.subTest(typed):
                self.client.post(url, self.product_data(unit_price=typed))
                self.product.refresh_from_db()
                self.assertEqual(str(self.product.unit_price), stored)
        # A thousand, or one and a quarter? Ask rather than guess.
        response = self.client.post(url, self.product_data(unit_price="1,250"))
        self.assertContains(response, "Enter a number such as", status_code=422)

    def test_a_date_without_a_time(self):
        response = self.client.post(
            "/admin/shop/product/add/", self.product_data(offer_ends_1="")
        )
        self.assertContains(response, "Enter a time as well.", status_code=422)

    def test_errors_link_to_their_fields(self):
        response = self.client.post(
            "/admin/shop/product/add/",
            self.product_data(name="", status="x", offer_ends_0="x"),
        )
        for target in ["id_name", "id_status_label", "id_offer_ends_label"]:
            self.assertContains(response, f'href="#{target}"', status_code=422)
            self.assertContains(response, f'id="{target}"', status_code=422)

    def test_asks_for_a_lost_file_again(self):
        image = SimpleUploadedFile("tea.png", PIXEL, "image/png")
        response = self.client.post(
            "/admin/shop/product/add/", self.product_data(unit_price="", image=image)
        )
        self.assertContains(response, "Choose “tea.png” again.", status_code=422)
        self.assertContains(response, "Image (choose the file again)", status_code=422)
        # Not when the file itself was the mistake.
        broken = SimpleUploadedFile("tea.pdf", b"x", "application/pdf")
        response = self.client.post(
            "/admin/shop/product/add/", self.product_data(image=broken)
        )
        self.assertContains(response, 'href="#id_image"', status_code=422)
        self.assertNotContains(response, "Choose “tea", status_code=422)

    def test_a_new_file_wins_over_remove(self):
        Product.objects.update(image="products/old.png")
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            image = SimpleUploadedFile("tea.png", PIXEL, "image/png")
            url = f"/admin/shop/product/{self.product.pk}/change/"
            data = self.product_data(image=image, **{"image-clear": "on"})
            self.assertEqual(self.client.post(url, data).status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.image.name, "products/tea.png")

    def test_a_copy_has_the_picture_too(self):
        url = f"/admin/shop/product/{self.product.pk}/change/"
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            self.product.image.save("tea.png", ContentFile(PIXEL))
            data = self.product_data(name="", _saveasnew="1")
            response = self.client.post(url, data)
            self.assertContains(response, "is copied along", status_code=422)
            self.assertNotContains(response, "Choose “tea", status_code=422)
            self.client.post(url, {**data, "name": "Copy"})
            copy = Product.objects.get(name="Copy")
            self.assertEqual(copy.image.read(), PIXEL)
            self.assertNotEqual(copy.image.name, self.product.image.name)
            # Unless it was taken off.
            self.client.post(url, {**data, "name": "Bare", "image-clear": "on"})
            self.assertFalse(Product.objects.get(name="Bare").image)

    def test_a_copy_has_the_files_of_rows_on_other_pages(self):
        link = Product._meta.get_field("category")
        other = Category.objects.create(name="Copy", slug="copy")
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            self.product.image.save("tea.png", ContentFile(PIXEL))
            copies.copy_row(Product.objects.get(pk=self.product.pk), link, other)
            copy = other.product_set.get()
            self.assertEqual(copy.image.read(), PIXEL)
            self.assertNotEqual(copy.image.name, self.product.image.name)
            # A file that's gone is no reason to leave out the row.
            Path(root, self.product.image.name).unlink()
            copies.copy_row(Product.objects.get(pk=self.product.pk), link, other)
            self.assertEqual(other.product_set.count(), 2)

    def test_a_copy_has_the_files_of_its_rows_after_a_mistake(self):
        class ProductInline(admin.TabularInline):
            model = Product
            fields = ["name", "supplier", "unit_price", "image"]
            extra = 0

        patch_admin(self, CategoryAdmin, save_as=True, inlines=[ProductInline])
        category = self.product.category
        url = f"/admin/shop/category/{category.pk}/change/"
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            self.product.image.save("tea.png", ContentFile(PIXEL))
            data = {
                "_saveasnew": "1",
                "name": "",
                "slug": "copy",
                "product_set-TOTAL_FORMS": 1,
                "product_set-INITIAL_FORMS": 1,
                "product_set-0-id": self.product.pk,
                "product_set-0-category": category.pk,
                "product_set-0-name": "Tea",
                "product_set-0-supplier": self.product.supplier_id,
                "product_set-0-unit_price": "1",
            }
            response = self.client.post(url, data)
            self.assertContains(response, "is copied along", status_code=422)
            source = re.search(
                r'name="product_set-0-_source" value="(\d+)"', response.content.decode()
            )
            self.client.post(
                url,
                {
                    **data,
                    "name": "Copy",
                    "product_set-INITIAL_FORMS": 0,
                    "product_set-0-id": "",
                    "product_set-0-_source": source[1],
                },
            )
            copy = Product.objects.get(category__name="Copy")
            self.assertEqual(copy.image.read(), PIXEL)

    def test_buttons_follow_what_is_stored(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        response = self.client.post(
            f"/admin/shop/order/{order.pk}/change/",
            {"status": "shipped", "lines-TOTAL_FORMS": 0, "lines-INITIAL_FORMS": 0},
        )
        self.assertContains(response, "Mark as shipped</button>", status_code=422)
        self.assertNotContains(response, "Refund</button>", status_code=422)

    def test_deleting_an_account(self):
        clerk = User.objects.create_user("clerk", password="pw", is_staff=True)
        LogEntry.objects.create(
            user=clerk, object_id="1", object_repr="x", action_flag=DELETION
        )
        response = self.client.get(f"/admin/auth/user/{clerk.pk}/delete/")
        self.assertContains(response, "erases 1 entry")
        self.assertNotContains(response, "account you’re using")
        url = f"/admin/auth/user/{self.superuser.pk}/delete/"
        self.assertContains(self.client.get(url), "account you’re using")
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 422)
        self.assertTrue(User.objects.filter(username="root").exists())
        self.client.post(url, {"post": "yes", "_lockout": "1"})
        self.assertFalse(User.objects.filter(username="root").exists())
        self.client.force_login(User.objects.create_superuser("boss"))
        response = self.client.post(
            "/admin/auth/user/",
            {"action": "delete_selected", "_selected_action": [clerk.pk]},
        )
        self.assertContains(response, "erases 1 entry")

    def test_says_why_lines_stay(self):
        order = Order.objects.create(customer=Customer.objects.create(company="B"))
        OrderLine.objects.create(order=order, product=self.product, unit_price=1)
        url = f"/admin/shop/order/{order.pk}/change/"
        self.assertNotContains(self.client.get(url), "can’t remove")
        self.login_with("change_order", "change_orderline")
        self.assertContains(self.client.get(url), "can’t remove order lines")

    def test_deleting_names_what_is_affected(self):
        response = self.client.get(f"/admin/shop/supplier/{self.supplier.pk}/delete/")
        self.assertContains(response, "1 product, which will have no supplier")
        response = self.client.post(
            "/admin/shop/tag/",
            {"action": "delete_selected", "_selected_action": [self.tag.pk]},
        )
        self.assertContains(response, "<li>Organic</li>")
        self.assertNotContains(response, "Product_tags object")

    def test_link_back_keeps_the_filters(self):
        url = f"/admin/shop/product/{self.product.pk}/change/"
        response = self.client.get(f"{url}?_changelist_filters=q%3Dtea%26p%3D2")
        self.assertContains(response, 'href="/admin/shop/product/?q=tea&amp;p=2"')

    def test_removing_your_own_access_needs_a_second_step(self):
        url = f"/admin/auth/user/{self.superuser.pk}/change/"
        data = {
            "username": "root",
            "is_active": "on",
            "is_staff": "on",
            "date_joined_0": "2026-12-01",
            "date_joined_1": "10:00:00",
        }
        response = self.client.post(url, data)
        self.assertContains(response, "removes your own access", status_code=422)
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_superuser)
        self.client.post(url, {**data, "_lockout": "1"})
        self.superuser.refresh_from_db()
        self.assertFalse(self.superuser.is_superuser)

    def test_half_a_range_still_applies(self):
        response = self.client.get(
            "/admin/shop/product/?unit_price__gte=20&unit_price__lte=abc"
        )
        self.assertContains(response, "Unit price, To: Enter a number.")
        self.assertContains(response, "No products match")

    def test_reversed_range(self):
        response = self.client.get(
            "/admin/shop/product/?unit_price__gte=20&unit_price__lte=5"
        )
        self.assertContains(response, "before the start of the range")

    def test_page_past_the_end_keeps_the_filters(self):
        for number in range(20):
            Product.objects.create(
                name=f"Tea {number}", category=self.category, unit_price=1
            )
        response = self.client.get("/admin/shop/product/?q=tea&p=99", follow=True)
        self.assertRedirects(response, "/admin/shop/product/?q=tea")
        self.assertContains(response, "doesn’t exist any more")

    def test_unknown_filter_says_so(self):
        response = self.client.get("/admin/shop/product/?category__id=x", follow=True)
        self.assertContains(response, "everything is shown")

    @since(5, 0)
    def test_date_filter_counts_match_what_they_give(self):
        patch_admin(self, OrderAdmin, list_filter=["ordered"])
        customer = Customer.objects.create(company="Bistro Lumen")
        today = timezone.localdate()
        Order.objects.create(customer=customer, ordered=today)
        Order.objects.create(customer=customer, ordered=today - timedelta(days=400))
        month = f"ordered__year={today.year}&ordered__month={today.month}"
        response = self.client.get(f"/admin/shop/order/?{month}&_facets=True")
        dates = next(
            f for f in response.context["list"].filters if str(f.title) == "ordered"
        )
        for choice in dates.choices:
            self.assertIn(month, choice["query_string"])
        self.assertTrue(dates.choices[0]["selected"])

    def test_enter_in_the_list_saves(self):
        Shipper.objects.create(name="Quick Parcel")
        page = self.client.get("/admin/shop/shipper/").text
        self.assertLess(page.index('name="_save"'), page.index('name="index"'))
