from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from backroom.dashboard import Chart, Number, Table

from .models import Category, Order, Product


def home(request):
    """What staff see first. Named in ``BACKROOM["HOME"]``."""
    if not request.user.has_perm("shop.view_order"):
        return []
    today = timezone.localdate()
    # Months without orders count too, so list them all first.
    months = [months_before(today, count) for count in range(5, -1, -1)]
    since = months[0]
    found = {
        row["month"]: row
        for row in Order.objects.filter(ordered__gte=since, ordered__lte=today)
        .annotate(month=TruncMonth("ordered"))
        .values("month")
        .annotate(
            orders=Count("pk", distinct=True),
            sales=Sum(
                ExpressionWrapper(
                    F("lines__quantity") * F("lines__unit_price"), DecimalField()
                ),
                filter=~Q(status__in=[Order.Status.REFUNDED, Order.Status.CANCELLED]),
            ),
        )
    }
    sales = [found.get(month, {}).get("sales") or 0 for month in months]
    orders_made = [found.get(month, {}).get("orders", 0) for month in months]
    names = [date_format(month, "M Y") for month in months]
    period = f"Since {date_format(since, 'F Y')}. {date_format(today, 'F')} isn’t over."
    low = Product.objects.filter(units_in_stock__lt=10, discontinued=False)
    categories = Category.objects.annotate(
        sold=Sum("product__orderline__quantity")
    ).order_by("-sold")
    orders = reverse("admin:shop_order_changelist", current_app=request.current_app)
    products = reverse("admin:shop_product_changelist", current_app=request.current_app)
    parts = [
        Number(
            "Open orders",
            Order.objects.filter(status="open").count(),
            url=f"{orders}?status__exact=open",
        ),
        Number(
            "Refunded",
            Order.objects.filter(status="refunded").count(),
            url=f"{orders}?status__exact=refunded",
        ),
        Chart(
            "Sales a month",
            labels=names,
            series={"Sales (EUR)": [round(value, 2) for value in sales]},
            note=f"{period} Without refunded and cancelled orders.",
        ),
        Chart(
            "Units sold by category",
            labels=[category.name for category in categories],
            series={"Units": [category.sold or 0 for category in categories]},
            kind="bar",
            note="In all orders so far.",
        ),
        Chart(
            "Orders a month",
            labels=names,
            series={"Orders": orders_made},
            kind="column",
            note=period,
        ),
    ]
    if request.user.has_perm("shop.view_product"):
        parts[1:1] = [
            Number("Needs restock", low.count(), url=f"{products}?stock=low"),
            Number(
                "Products on sale",
                Product.objects.filter(status="published").count(),
                url=f"{products}?status__exact=published",
            ),
        ]
        parts.append(
            Table(
                "Lowest stock",
                ["Product", "Left"],
                [
                    [
                        (
                            product.name,
                            reverse(
                                "admin:shop_product_change",
                                args=[product.pk],
                                current_app=request.current_app,
                            ),
                        ),
                        product.units_in_stock,
                    ]
                    for product in low.order_by("units_in_stock")[:6]
                ],
                empty="Everything is in stock.",
                url=f"{products}?stock=low",
            )
        )
    return parts


def months_before(day, count):
    """The first day of the month, ``count`` months earlier."""
    months = day.year * 12 + day.month - 1 - count
    return day.replace(year=months // 12, month=months % 12 + 1, day=1)
