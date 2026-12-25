"""Work that takes longer than a request. A real shop would hand it to a task queue."""

import time
from threading import Thread

from django.db import connection, transaction
from django.urls import reverse

from backroom import progress

from .models import Product


def start_check(request, keys):
    job = progress.start(request, "Product check", total=len(keys))
    thread = Thread(target=check_products, args=[job.key, keys], daemon=True)
    # What the thread looks for has to be stored first.
    transaction.on_commit(thread.start)


def check_products(job_key, keys, pause=0.4):
    try:
        with progress.resume(job_key) as job:
            incomplete = []
            for product in job.track(Product.objects.filter(pk__in=keys)):
                job.say(product.name)
                if not product.description:
                    incomplete.append(product)
                time.sleep(pause)  # Something slow, such as asking the supplier.
            if not incomplete:
                job.finish("All of them have a description.")
                return
            names = ", ".join(product.name for product in incomplete[:3])
            more = " and others" if len(incomplete) > 3 else ""
            # The strip links there, so nobody has to look for them.
            chosen = ",".join(str(product.pk) for product in incomplete)
            job.finish(
                f"{len(incomplete)} of {len(keys)} have no description: {names}{more}.",
                url=f"{reverse('admin:shop_product_changelist')}?id__in={chosen}",
            )
    finally:
        # Django only closes those of requests.
        connection.close()
