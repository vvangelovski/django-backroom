"""
Plain Django admin code, which also runs in Django's own admin.

The extras are the optional filters, tabs, conditional field and rich text on
ProductAdmin, and the sortable order lines, and the row and detail actions on
OrderAdmin. Django's admin ignores them.
"""

from functools import partial

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import DecimalField, F, Sum
from django.forms import BaseInlineFormSet
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from backroom.actions import action
from backroom.filters import (
    AutocompleteFilter,
    DateRangeFilter,
    MultipleChoiceFilter,
    NumberRangeFilter,
    TextFilter,
)

from .models import (
    Category,
    Customer,
    Order,
    OrderLine,
    Photo,
    Product,
    Shipper,
    Supplier,
    Tag,
)
from .work import start_check

try:
    # New in Django 5.2. This attribute says it was written with Turbo in mind.
    from django.forms import Script

    price_script = Script("shop/price.js", defer=True, **{"data-turbo": True})
except ImportError:
    price_script = "shop/price.js"

admin.site.site_header = "Harbour Wholesale"
admin.site.site_url = None  # The shop has no public pages.
admin.site.unregister(User)
admin.site.register(Tag)


@admin.register(User)
class StaffAdmin(UserAdmin):
    list_display = ["username", "email", "is_active", "is_staff", "last_login"]

    # Otherwise anyone who may change users can make themselves a superuser.

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if request.user.is_superuser:
            return fields
        return [*fields, "is_superuser", "is_staff", "groups", "user_permissions"]

    def has_change_permission(self, request, obj=None):
        is_above = (
            obj is not None and obj.is_superuser and not request.user.is_superuser
        )
        return not is_above and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        is_above = (
            obj is not None and obj.is_superuser and not request.user.is_superuser
        )
        return not is_above and super().has_delete_permission(request, obj)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Shipper)
class ShipperAdmin(admin.ModelAdmin):
    list_display = ["name", "phone"]
    list_editable = ["phone"]
    ordering = ["name"]


class PhotoInline(admin.TabularInline):
    model = Photo
    gallery = True
    ordering_field = "position"
    picture_fields = {
        "picture": {
            "alt": "alt_text",
            "focus": "focus",
            "ratios": ["free", ("Card", "4:3"), ("Banner", "3:1")],
            "max_size": 2400,
        }
    }


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["name", "country", "email"]
    list_filter = ["country"]
    search_fields = ["name"]
    ordering = ["name"]
    inlines = [PhotoInline]


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["company", "contact", "city", "country"]
    search_fields = ["company", "contact", "city"]
    readonly_fields = ["orders"]

    def orders(self, obj):
        if obj.pk is None:
            return "None yet"
        url = reverse("admin:shop_order_changelist", current_app=self.admin_site.name)
        return format_html(
            '<a href="{}?customer__id__exact={}">{} orders</a>',
            url,
            obj.pk,
            obj.order_set.count(),
        )


class RestockFilter(admin.SimpleListFilter):
    title = "stock"
    parameter_name = "stock"

    def lookups(self, request, model_admin):
        return [("low", "Needs restock"), ("ok", "Enough"), ("none", "Not counted")]

    def queryset(self, request, queryset):
        if self.value() == "low":
            return queryset.filter(units_in_stock__lt=10)
        if self.value() == "ok":
            return queryset.filter(units_in_stock__gte=10)
        if self.value() == "none":
            return queryset.filter(units_in_stock=None)
        return queryset


def publish(model_admin, request, queryset):
    drafts = queryset.exclude(status=Product.Status.PUBLISHED)
    count = drafts.update(status=Product.Status.PUBLISHED)
    model_admin.message_user(request, f"{count} published.")


# These work like the arguments of @admin.action and @admin.display, which are new in
# Django 3.2. The example also runs on older versions.
publish.short_description = "Publish selected products"
publish.allowed_permissions = ["change"]


def move_to(category, model_admin, request, queryset):
    count = queryset.exclude(category=category).update(category=category)
    model_admin.message_user(request, f"{count} moved to {category}.")


def check(model_admin, request, queryset):
    start_check(request, list(queryset.values_list("pk", flat=True)))


check.short_description = "Check selected products"
check.allowed_permissions = ["view"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "photo",
        "category",
        "supplier",
        "unit_price",
        "status",
        "discontinued",
        "available_from",
        "units_in_stock",
        "needs_restock",
    ]
    list_filter = [
        "status",
        "category",
        RestockFilter,
        ("supplier", AutocompleteFilter),
        ("unit_price", NumberRangeFilter),
        ("available_from", DateRangeFilter),
        ("description", TextFilter),
    ]
    list_per_page = 20
    search_fields = ["name"]
    ordering = ["name"]
    actions = [publish, check]
    status_labels = {
        "status": {
            Product.Status.DRAFT: "neutral",
            Product.Status.PUBLISHED: "success",
        }
    }
    autocomplete_fields = ["supplier"]
    filter_horizontal = ["tags"]
    radio_fields = {"status": admin.HORIZONTAL}
    readonly_fields = ["created"]
    rich_text_fields = ["description"]
    conditional_fields = {"offer_ends": {"discontinued": False}}
    save_as = True
    fieldsets = [
        (None, {"fields": ["name", ("category", "supplier")]}),
        (
            "Description",
            {"classes": ["tab"], "fields": ["image", "description", "tags"]},
        ),
        (
            "Selling",
            {
                "classes": ["tab"],
                "fields": [
                    "status",
                    "unit_price",
                    "units_in_stock",
                    "discontinued",
                    "available_from",
                    "offer_ends",
                ],
            },
        ),
        ("Record", {"classes": ["collapse"], "fields": ["created"]}),
    ]

    @admin.display(description="Picture")
    def photo(self, product):
        if not product.image:
            return None
        # The name is beside it, so it needs no text of its own.
        return format_html(
            '<img src="{}" alt="" width="60" height="40" loading="lazy" '
            'style="object-fit: cover; border-radius: 4px">',
            product.image.url,
        )

    def get_actions(self, request, action_location=None):
        # Django 6.1 has the second argument, and warns if it's missing here.
        location = {"action_location": action_location} if action_location else {}
        actions = super().get_actions(request, **location)
        # None in a pop-up, where a row is only picked.
        if actions and self.has_change_permission(request):
            for category in Category.objects.all():
                name = f"move_to_{category.pk}"
                label = f"Move to {category}".replace("%", "%%")
                actions[name] = (partial(move_to, category), name, label)
        return actions

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        ends = obj.offer_ends
        if "offer_ends" in form.changed_data and ends and ends < timezone.now():
            text = f"The offer for {obj} is over already. Is the date right?"
            self.message_user(request, text, "warning")

    def needs_restock(self, obj):
        return None if obj.units_in_stock is None else obj.units_in_stock < 10

    needs_restock.boolean = True
    needs_restock.short_description = "Needs restock"


class OrderLineFormSet(BaseInlineFormSet):
    default_error_messages = {"too_few_forms": "Add at least one line."}


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    autocomplete_fields = ["product"]
    formset = OrderLineFormSet
    ordering_field = "position"
    extra = 0
    min_num = 1

    class Media:
        js = [price_script]

    def get_formset(self, request, obj=None, **kwargs):
        return super().get_formset(request, obj, validate_min=True, **kwargs)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "__str__",
        "customer",
        "status",
        "ordered",
        "required",
        "shipped",
        "total",
    ]
    list_filter = [
        ("status", MultipleChoiceFilter),
        ("customer", AutocompleteFilter),
        ("ordered", DateRangeFilter),
        "shipper",
    ]
    search_fields = ["=pk", "customer__company"]
    conditional_fields = {
        "reason": {"status": ["refunded", "cancelled"]},
        # An open order has no such date. See Order.clean().
        "shipped": {"status": ["shipped", "refunded", "cancelled"]},
    }
    radio_fields = {"status": admin.HORIZONTAL}
    date_hierarchy = "ordered"
    ordering = ["-ordered", "-pk"]
    autocomplete_fields = ["customer"]
    fields = [
        "customer",
        "status",
        "reason",
        "shipper",
        ("ordered", "required", "shipped"),
        "total",
    ]
    readonly_fields = ["total"]
    inlines = [OrderLineInline]
    status_labels = {
        "status": {
            Order.Status.OPEN: "info",
            Order.Status.SHIPPED: "success",
            Order.Status.REFUNDED: "warning",
            Order.Status.CANCELLED: "neutral",
        }
    }
    row_details = ["shipper", "reason", OrderLineInline]
    row_actions = ["mark_shipped"]
    object_actions = ["mark_shipped", "refund", "copy"]

    def get_queryset(self, request):
        total = Sum(
            F("lines__unit_price") * F("lines__quantity"), output_field=DecimalField()
        )
        return super().get_queryset(request).annotate(total=total)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if form.instance.status != Order.Status.OPEN:
            return
        for line in form.instance.lines.select_related("product"):
            product, left = line.product, line.product.units_in_stock
            text = ""
            if product.status == Product.Status.DRAFT:
                text = f"{product} is a draft, so it isn’t in the catalogue."
            elif left is not None and left < line.quantity:
                text = f"There are {left} of {product} in stock, for {line.quantity} on this order."
            if text:
                self.message_user(request, text, "warning")

    def total(self, obj):
        total = getattr(obj, "total", None)
        return None if total is None else round(total, 2)

    total.admin_order_field = "total"
    total.short_description = "Total (EUR)"

    def get_urls(self):
        view = self.admin_site.admin_view(self.price)
        return [
            path("price/<int:pk>/", view, name="shop_order_price"),
            *super().get_urls(),
        ]

    def price(self, request, pk):
        """The price of a product. See static/shop/price.js."""
        if not request.user.has_perm("shop.view_product"):
            raise PermissionDenied
        product = get_object_or_404(Product, pk=pk)
        return JsonResponse({"price": str(product.unit_price)})

    def has_ship_permission(self, request, obj=None):
        is_open = obj is None or obj.status == Order.Status.OPEN
        return is_open and self.has_change_permission(request, obj)

    def has_refund_permission(self, request, obj=None):
        is_shipped = obj is None or obj.status == Order.Status.SHIPPED
        return is_shipped and self.has_change_permission(request, obj)

    @action(description="Mark as shipped", permissions=["ship"])
    def mark_shipped(self, request, obj):
        obj.status = Order.Status.SHIPPED
        obj.shipped = timezone.localdate()
        obj.save()
        self.log_change(request, obj, "Marked as shipped.")
        self.message_user(request, f"{obj} is marked as shipped.")

    @action(description="Copy", permissions=["add"])
    def copy(self, request, obj):
        lines = list(obj.lines.all())
        order = Order.objects.create(customer=obj.customer, shipper=obj.shipper)
        for line in lines:
            line.pk, line.order = None, order
        OrderLine.objects.bulk_create(lines)
        self.log_addition(request, order, f"Copied from {obj}.")
        self.message_user(request, f"This is {order}, a copy of {obj}.")
        return redirect(
            reverse(
                "admin:shop_order_change",
                args=[order.pk],
                current_app=self.admin_site.name,
            )
        )

    @action(
        description="Refund",
        permissions=["refund"],
        confirm="Refund this order? To note a reason, choose Refunded in the form instead.",
        danger=True,
    )
    def refund(self, request, obj):
        obj.status = Order.Status.REFUNDED
        obj.save()
        self.log_change(request, obj, "Refunded.")
        self.message_user(request, f"{obj} is refunded.")
