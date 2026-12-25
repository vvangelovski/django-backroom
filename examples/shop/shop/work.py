"""Work that takes longer than a request. A real shop would hand it to a task queue."""

import time
from threading import Thread

from django.db import connection, transaction

from backroom import progress

from .models import Product


def start_check(request, keys):
    job = progress.start(request, "Checking products", total=len(keys))
    thread = Thread(target=check_products, args=[job.key, keys], daemon=True)
    # What the thread looks for has to be stored first.
    transaction.on_commit(thread.start)


def check_products(job_key, keys, pause=0.4):
    try:
        with progress.resume(job_key) as job:
            incomplete = 0
            for product in job.track(Product.objects.filter(pk__in=keys)):
                job.say(product.name)
                incomplete += not product.description
                time.sleep(pause)  # Something slow, such as asking the supplier.
            job.finish(f"{incomplete} of {len(keys)} have no description.")
    finally:
        # Django only closes those of requests.
        connection.close()
