"""The templates and blocks that docs/guides/templates.md promises to projects."""

import re
from pathlib import Path

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import override_settings
from django.urls import path
from shop.models import Category, Customer, Order, Product, Supplier

from backroom import compat

from .test_overrides import OverrideTestCase, own_templates

GUIDE = Path(__file__).parents[1] / "docs/guides/templates.md"

PROMISED = {
    "base": ["head", "sidebar", "notice", "content"],
    "card": ["heading", "card"],
    "index": ["dashboard", "models", "recent"],
    "list": ["links", "above", "below"],
    "form": ["links", "above", "fields", "buttons", "below"],
    "delete": ["above"],
    "delete_selected": ["above"],
    "history": ["above"],
    "login": ["above", "fields", "buttons", "below"],
}


def guide_templates():
    """The guide's examples that start with the file they belong in."""
    found = re.findall(
        r"```html\+django\n\{# (?:shop/)?templates/(\S+) #\}\n(.*?)```",
        GUIDE.read_text(),
        re.S,
    )
    # The first is a shorter version of a later one.
    return dict(found)


def adding(name, *blocks, text="own"):
    """A template that adds a mark to each block and keeps what was there."""
    return f'{{% extends "backroom/{name}.html" %}}' + "".join(
        f"{{% block {block} %}}{{{{ block.super }}}}<i>{text}-{block}</i>{{% endblock %}}"
        for block in blocks
    )


@override_settings(BACKROOM={})
class TemplateTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        LogEntry.objects.create(
            user=self.superuser,
            content_type=ContentType.objects.get_for_model(Category),
            object_id=self.category.pk,
            object_repr="Tea",
            action_flag=CHANGE,
        )
        self.list_url = "/admin/shop/category/"
        self.form_url = f"{self.list_url}{self.category.pk}/change/"

    def pages(self):
        yield "index", self.client.get("/admin/")
        yield "list", self.client.get(self.list_url)
        yield "form", self.client.get(self.form_url)
        yield "delete", self.client.get(f"{self.list_url}{self.category.pk}/delete/")
        yield "history", self.client.get(f"{self.list_url}{self.category.pk}/history/")
        data = {"action": "delete_selected", "_selected_action": self.category.pk}
        yield "delete_selected", self.client.post(self.list_url, data)
        self.client.logout()
        yield "login", self.client.get("/admin/login/")

    def test_every_promised_block(self):
        self.mount((Category, admin.ModelAdmin))
        plain = {name: response.text for name, response in self.pages()}
        self.client.force_login(self.superuser)
        files = {
            f"backroom/{name}.html": adding(name, *blocks)
            for name, blocks in PROMISED.items()
            if name not in ("base", "card")
        }
        files["backroom/base.html"] = adding("base", "head", "sidebar", "notice")
        with own_templates(files):
            for name, response in self.pages():
                blocks = [*PROMISED[name], "head", "notice"]
                if name != "login":
                    blocks.append("sidebar")
                with self.subTest(name):
                    found = re.findall(r"<i>own-(\w+)</i>", response.text)
                    self.assertCountEqual(found, blocks)
                    # Without the additions it's the page as it was.
                    rest = re.sub(r"<i>own-\w+</i>", "", response.text)
                    self.assertEqual(self.shape(rest), self.shape(plain[name]))

    @staticmethod
    def shape(html):
        return re.sub(r"\s+", "", re.sub(r'(value|nonce|content)="[^"]*"', "", html))

    def test_the_guide_has_every_block(self):
        rows = re.findall(
            r"^\| `backroom/(\w+)\.html` \| `(\w+)` \|", GUIDE.read_text(), re.M
        )
        promised = [(name, block) for name in PROMISED for block in PROMISED[name]]
        self.assertCountEqual(rows, promised)

    def test_the_closest_template_wins(self):
        self.mount((Category, admin.ModelAdmin), (Supplier, admin.ModelAdmin))
        for name in ["list", "form", "delete", "history", "delete_selected"]:
            with self.subTest(name):
                files = {
                    f"backroom/{name}.html": adding(name, "above", text="all"),
                    f"backroom/shop/{name}.html": adding(name, "above", text="app"),
                }
                with own_templates(files):
                    text = dict(self.pages())[name].text
                    # The app's extends the project's, which extends ours.
                    self.assertIn("<i>all-above</i><i>app-above</i>", text)
                self.client.force_login(self.superuser)
                files = {f"backroom/shop/category/{name}.html": adding(name, "above")}
                with own_templates(files):
                    self.assertIn("<i>own-above</i>", dict(self.pages())[name].text)
                    self.client.force_login(self.superuser)
                    if name == "list":
                        other = self.client.get("/admin/shop/supplier/")
                        self.assertNotContains(other, "own-above")
                self.client.force_login(self.superuser)

    def test_the_page_of_one_app(self):
        self.mount((Category, admin.ModelAdmin))
        files = {"backroom/shop/index.html": adding("index", "models")}
        with own_templates(files):
            self.assertContains(self.client.get("/admin/shop/"), "own-models")
            self.assertNotContains(self.client.get("/admin/"), "own-models")

    def test_the_list_that_is_shown(self):
        """How projects put totals on Django's list. The search changes them."""

        class Totals(admin.ModelAdmin):
            search_fields = ["name"]

            def changelist_view(self, request, extra_context=None):
                response = super().changelist_view(request, extra_context)
                if changelist := getattr(response, "context_data", {}).get("cl"):
                    response.context_data["total"] = changelist.queryset.count()
                return response

        Category.objects.create(name="Coffee", slug="coffee")
        self.mount((Category, Totals))
        text = (
            '{% extends "backroom/list.html" %}'
            "{% block below %}Total: {{ total }}{% endblock %}"
        )
        with own_templates({"backroom/shop/category/list.html": text}):
            everything = self.client.get(self.list_url)
            self.assertContains(everything, "Total: 2")
            # Inside what a search replaces.
            frame = everything.text.partition("<turbo-frame")[2]
            self.assertIn("Total: 2", frame.partition("</turbo-frame>")[0])
            self.assertContains(self.client.get(f"{self.list_url}?q=cof"), "Total: 1")

    def test_a_button_of_the_form(self):
        class Sending(admin.ModelAdmin):
            def response_change(self, request, obj):
                if "_send" in request.POST:
                    self.message_user(request, f"Sent {obj}")
                return super().response_change(request, obj)

        self.mount((Category, Sending))
        text = (
            '{% extends "backroom/form.html" %}{% block buttons %}{{ block.super }}'
            '<button class="br-button" name="_send" value="1">Send</button>{% endblock %}'
        )
        with own_templates({"backroom/shop/category/form.html": text}):
            page = self.client.get(self.form_url).text
            form = page.partition('<form method="post" novalidate')[2]
            self.assertIn('name="_send"', form.partition("</form>")[0])
            data = {"name": "Teas", "slug": "teas", "_send": "1"}
            response = self.client.post(self.form_url, data, follow=True)
        self.assertContains(response, "Sent Teas")

    def reasons(self, page="form", cls=admin.ModelAdmin, model=Category):
        return compat.django_page_reasons(cls(model, admin.site), page)

    def test_a_template_of_ours_moves_a_page_over(self):
        class Old(admin.ModelAdmin):
            change_form_template = "crm/form.html"

        class Changed(Old):
            def render_change_form(self, *args, **kwargs):
                return super().render_change_form(*args, **kwargs)

        old = "<p>Django's</p>"
        files = {
            "crm/form.html": old,
            "admin/shop/submit_line.html": old,
            "admin/shop/category/change_form.html": old,
        }
        everything = [*files][1:]
        with own_templates(files):
            self.assertEqual(
                self.reasons(cls=Old), ["change_form_template", *everything]
            )
        with own_templates({**files, "backroom/shop/form.html": adding("form")}):
            # The one for this model may add something that nobody has moved yet.
            self.assertEqual(self.reasons(), everything[1:])
            self.assertEqual(self.reasons(model=Product), [])
            self.assertEqual(
                self.reasons(cls=Old, model=Product), ["change_form_template"]
            )
        files["backroom/shop/category/form.html"] = adding("form", "above")
        with own_templates(files):
            self.assertEqual(self.reasons(cls=Old), [])
            # A method can do more than a template shows.
            self.assertEqual(self.reasons(cls=Changed), ["render_change_form"])
            self.assertEqual(self.reasons(model=Product), everything[:1])
            self.mount((Category, Old))
            self.assertContains(self.client.get(self.form_url), "own-above")

    def test_the_examples_in_the_guide(self):
        """Each one that says where it goes, all at once, as a project would have it."""

        class Orders(admin.ModelAdmin):
            def get_urls(self):
                view = self.admin_site.admin_view(lambda request, pk=0: None)
                return [
                    path("late/", view, name="shop_order_late"),
                    path("<int:pk>/packing/", view, name="shop_order_packing"),
                    *super().get_urls(),
                ]

        class Products(admin.ModelAdmin):
            def changelist_view(self, request, extra_context=None):
                return super().changelist_view(request, {"total": 3})

        self.mount(
            (Order, Orders),
            (Product, Products),
            (Customer, admin.ModelAdmin),
            extra=[path("forgot/", self.client.get, name="password_reset")],
        )
        customer = Customer.objects.create(company="Rose Café", country="FR")
        order = Order.objects.create(customer=customer, shipped="2026-12-24")
        orders, customers = "/admin/shop/order/", "/admin/shop/customer/"
        chosen = {"action": "delete_selected", "_selected_action": customer.pk}
        with own_templates(guide_templates()):
            for url, *texts in [
                ("/admin/", "Backups run at 18:00", "Friday", "Everything in the shop"),
                (orders, "Late orders", "every ten minutes"),
                ("/admin/shop/product/", "In stock: <strong>3</strong>"),
                (f"{orders}{order.pk}/change/", "Packing list", "left the warehouse"),
                (f"{orders}add/", "Note for the driver", "Save and ship", "Map of the"),
                (f"{customers}{customer.pk}/delete/", "Did Rose Café ask for this?"),
                (f"{customers}{customer.pk}/history/", "in the archive"),
            ]:
                page = self.client.get(url)
                for text in texts:
                    with self.subTest(url, text=text):
                        self.assertContains(page, text)
            self.assertContains(self.client.post(customers, chosen), "Did they ask")
            self.client.logout()
            page = self.client.get("/admin/login/")
            for text in [
                "for the till",
                "Capitals",
                "Start work",
                "I forgot",
                "with Google",
            ]:
                self.assertContains(page, text)
