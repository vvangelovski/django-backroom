"""
What a project can add to Backroom with Turbo and Stimulus. The guide
``docs/guides/turbo.md`` goes through it, and a test compares the two.
"""

from decimal import Decimal

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_POST
from shop.models import Customer, Order, OrderLine, Product

from . import courier
from .forms import NoteForm, RaiseForm, StatusForm
from .models import DeskOrder, PackedLine


class LineInline(admin.TabularInline):
    model = OrderLine
    fields = ["product", "unit_price", "quantity"]
    autocomplete_fields = ["product"]
    extra = 0


@admin.register(DeskOrder)
class DeskOrderAdmin(admin.ModelAdmin):
    list_display = ["__str__", "customer", "ordered", "quick_status", "peek_link"]
    search_fields = ["=pk", "customer__company"]
    list_per_page = 20
    autocomplete_fields = ["customer"]
    fields = ["customer", "customer_card", "shipper", "courier", "running_total"]
    readonly_fields = ["customer_card", "courier", "running_total"]
    inlines = [LineInline]

    # Addresses

    def get_urls(self):
        pages = [
            ("<int:pk>/courier/", self.courier_view, "courier"),
            ("customer/", self.customer_view, "customer"),
            ("<int:pk>/notes/", self.notes_view, "notes"),
            ("<int:pk>/status/", self.status_view, "status"),
            ("<int:pk>/peek/", self.peek_view, "peek"),
            ("raise-prices/", self.raise_view, "raise"),
            ("<int:pk>/pack/", require_POST(self.pack_view), "pack"),
            ("board/", self.board_view, "board"),
            ("<int:pk>/move/", require_POST(self.move_view), "move"),
            ("<int:pk>/about/<slug:tab>/", self.about_view, "about"),
        ]
        wrap = self.admin_site.admin_view
        return [
            *(path(url, wrap(view), name=f"desk_{name}") for url, view, name in pages),
            *super().get_urls(),
        ]

    def address(self, name, *args):
        site = self.admin_site.name
        return reverse(f"admin:desk_{name}", args=args, current_app=site)

    def get_order(self, request, pk, change=False):
        order = get_object_or_404(self.get_queryset(request), pk=pk)
        if change:
            allowed = self.has_change_permission(request, order)
        else:
            allowed = self.has_view_permission(request, order)
        if not allowed:
            raise PermissionDenied
        return order

    def get_list_links(self, request):
        return [
            ("Board", self.address("board")),
            ("Raise prices", self.address("raise")),
        ]

    # Slow information later

    def courier(self, order):
        if not order.shipped:
            return "Not shipped yet"
        return format_html(
            '<turbo-frame id="courier" src="{}">Asking the courier…</turbo-frame>',
            self.address("courier", order.pk),
        )

    def courier_view(self, request, pk):
        order = self.get_order(request, pk)
        try:
            place = courier.where_is(order)
        except OSError:
            place = None
        return render(request, "desk/courier.html", {"order": order, "place": place})

    # Details of what was just picked

    def customer_card(self, order):
        address = self.address("customer")
        return format_html(
            '<turbo-frame id="customer-card" src="{}?customer={}"'
            ' data-controller="follow" data-follow-field-value="customer"'
            ' data-follow-url-value="{}"></turbo-frame>',
            address,
            order.customer_id or "",
            address,
        )

    customer_card.short_description = "About them"

    def customer_view(self, request):
        if not request.user.has_perm("shop.view_customer"):
            raise PermissionDenied
        pk = request.GET.get("customer", "")
        customer = Customer.objects.filter(pk=pk).first() if pk.isdecimal() else None
        return render(request, "desk/customer_card.html", {"customer": customer})

    # Notes under the form

    def notes_view(self, request, pk):
        order = self.get_order(request, pk)
        can_add = self.has_change_permission(request, order)
        form = NoteForm(request.POST or None)
        if request.method == "POST":
            if not can_add:
                raise PermissionDenied
            if form.is_valid():
                form.instance.order = order
                form.instance.author = request.user
                form.save()
                return redirect(request.path)
        return render(
            request,
            "desk/notes.html",
            {"order": order, "form": form, "can_add": can_add},
            status=422 if form.errors else 200,
        )

    # Change one value in a list

    def quick_status(self, order):
        return format_html(
            '<turbo-frame id="status-{}"><a href="{}?edit=1">{}</a></turbo-frame>',
            order.pk,
            self.address("status", order.pk),
            order.get_status_display(),
        )

    quick_status.short_description = "Status"
    quick_status.admin_order_field = "status"

    def get_list_display(self, request):
        columns = super().get_list_display(request)
        if self.has_change_permission(request):
            return columns
        return ["status" if name == "quick_status" else name for name in columns]

    def status_view(self, request, pk):
        order = self.get_order(request, pk, change=True)
        form = StatusForm(request.POST or None, instance=order)
        if request.method == "POST" and form.is_valid():
            form.save()
            self.log_change(request, order, "Changed the status in the list.")
            return redirect(request.path)
        return render(
            request,
            "desk/status.html",
            {"order": order, "form": form, "is_editing": "edit" in request.GET},
            status=422 if form.errors else 200,
        )

    # A quick look

    def peek_link(self, order):
        return format_html(
            '<a href="{}" data-turbo-frame="peek">Peek</a>',
            self.address("peek", order.pk),
        )

    peek_link.short_description = "Quick look"

    def peek_view(self, request, pk):
        order = self.get_order(request, pk)
        return render(request, "desk/peek.html", {"order": order})

    # A preview while typing

    def raise_view(self, request):
        if not request.user.has_perm("shop.change_product"):
            raise PermissionDenied
        form = RaiseForm(request.POST or request.GET or None)
        products = []
        if form.is_valid():
            products = Product.objects.order_by("name")
            if form.cleaned_data["category"]:
                products = products.filter(category=form.cleaned_data["category"])
            factor = 1 + form.cleaned_data["percent"] / 100
            for product in products:
                price = product.unit_price * factor
                product.new_price = price.quantize(Decimal("0.01"))
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                for product in products:
                    product.unit_price = product.new_price
                    product.save(update_fields=["unit_price"])
                    self.log_change(request, product, "Raised the price.")
            messages.success(request, f"{len(products)} prices changed.")
            return redirect(self.address("raise"))
        return TemplateResponse(
            request,
            "desk/raise_prices.html",
            {"title": "Raise prices", "form": form, "products": products},
            status=422 if form.errors and request.method == "POST" else 200,
        )

    # One button, several updates

    def pack_view(self, request, pk):
        order = self.get_order(request, pk, change=True)
        if "nothing" in request.POST:
            lines = list(order.lines_to_pack)
            PackedLine.objects.filter(line__in=lines).delete()
        else:
            line = get_object_or_404(order.lines, pk=request.POST.get("line"))
            if request.POST.get("packed"):
                PackedLine.objects.get_or_create(line=line)
            else:
                PackedLine.objects.filter(line=line).delete()
            lines = [line]
        # Read them again, as they are now.
        lines = order.lines_to_pack.filter(pk__in=[line.pk for line in lines])
        return render(
            request,
            "desk/packed.html",
            {"order": order, "lines": lines, "is_pressed": "line" in request.POST},
            content_type="text/vnd.turbo-stream.html",
        )

    # A board

    def board_view(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        orders = self.get_queryset(request).select_related("customer")
        columns = []
        for value, label in Order.Status.choices:
            found = orders.filter(status=value)
            columns.append((value, label, found[:5], found.count()))
        return TemplateResponse(
            request,
            "desk/board.html",
            {"title": "Board", "columns": columns, "moved": request.GET.get("moved")},
        )

    def move_view(self, request, pk):
        order = self.get_order(request, pk, change=True)
        form = StatusForm(request.POST, instance=order)
        if form.is_valid():
            form.save()
            self.log_change(request, order, "Moved on the board.")
        return redirect(f"{self.address('board')}?moved={order.pk}")

    # Tabs

    def about_view(self, request, pk, tab):
        order = self.get_order(request, pk)
        if not request.user.has_perm("shop.view_customer"):
            raise PermissionDenied
        return render(request, "desk/about.html", {"order": order, "tab": tab})

    # A running total

    def running_total(self, order):
        lines = order.lines.all() if order.pk else []
        total = sum(line.unit_price * line.quantity for line in lines)
        return format_html(
            '<span data-controller="total" data-action="{}">{}</span>',
            "input@document->total#update change@document->total#update"
            " formset:added@document->total#update"
            " formset:removed@document->total#update",
            f"{total:.2f}",
        )

    running_total.short_description = "Total (EUR)"
