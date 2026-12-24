"""Times the same pages in Backroom and in Django's admin, on a big database."""

import statistics
import sys
import time

import django

django.setup()

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from shop.models import Order, Product

RUNS = 5
OURS, DJANGOS = "/admin", "/django-admin"


def pages():
    order = Order.objects.order_by("pk")[500_000].pk
    product = Product.objects.order_by("pk")[500_000]
    lookup = "app_label=shop&model_name=orderline&field_name=product"
    return {
        "Products, first page": "/shop/product/",
        "Products, last page": "/shop/product/?p=50000",
        "Products, search": f"/shop/product/?q={product.name.split()[0]}",
        "Products, search without a match": "/shop/product/?q=zzzz",
        "Products, by status": "/shop/product/?status__exact=draft",
        "Products, sorted by price": "/shop/product/?o=4",
        "Orders, first page": "/shop/order/",
        "Orders, one month": "/shop/order/?ordered__year=2022&ordered__month=5",
        "Orders, search": "/shop/order/?q=trading+777",
        "Customers, first page": "/shop/customer/",
        "An order": f"/shop/order/{order}/change/",
        "A product": f"/shop/product/{product.pk}/change/",
        "Look-up": f"/autocomplete/?{lookup}&term={product.name.split()[0]}",
        "Look-up, one match": f"/autocomplete/?{lookup}&term={product.name}",
        "Look-up, before typing": f"/autocomplete/?{lookup}&term=",
        "Search box": f"/search/?term={product.name.split()[0]}",
        "Search box, common word": "/search/?term=olives",
    }


def measure(client, path):
    times, queries = [], []
    for _ in range(RUNS):
        with CaptureQueriesContext(connection) as captured:
            start = time.perf_counter()
            response = client.get(path, follow=True)
            times.append(time.perf_counter() - start)
        if response.status_code != 200:
            return None
        queries = captured.captured_queries
    return statistics.median(times), queries


@override_settings(ALLOWED_HOSTS=["testserver"])
def main():
    connection.cursor().execute("SELECT 1")
    user = User.objects.filter(username="benchmark").first()
    user = user or User.objects.create_superuser("benchmark")
    client = Client()
    client.force_login(user)
    print("| Page | Django | | Backroom | |")
    print("| --- | --: | --: | --: | --: |")
    for name, path in pages().items():
        if sys.argv[1:] and not any(word in name for word in sys.argv[1:]):
            continue
        cells = []
        for prefix in (DJANGOS, OURS):
            result = measure(client, prefix + path)
            if result is None:
                cells.append("– | –")
                continue
            seconds, queries = result
            cells.append(f"{seconds * 1000:,.0f} ms | {len(queries)}")
            if "-v" in sys.argv:
                for query in sorted(queries, key=lambda q: -float(q["time"]))[:4]:
                    print("   ", prefix, query["time"], query["sql"][:300])
        print(f"| {name} | {' | '.join(cells)} |", flush=True)


main()
