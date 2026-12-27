# Running a long job and handing over a file

Someone picks 800 orders and wants the delivery notes. That takes minutes, and a page can't wait that long. With this
recipe they carry on working, see [how far it is](progress.md) on every page, and get a link to the file when it's done.

![Someone starts a check of products. A strip above the list counts up to 20 and then shows the result](../_static/screenshots/progress-moving.webp)

It makes [the PDFs of the other recipe](pdf.md). A large export, a mailing or a recalculation has the same shape.

## A place for the file

```python
# shop/models.py
from django.conf import settings

...
from django.core.files.storage import FileSystemStorage
from django.db import models

...


def private_files():
    return FileSystemStorage(location=settings.PRIVATE_ROOT)


class PreparedFile(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE)
    file = models.FileField(storage=private_files, upload_to="prepared")
    created = models.DateTimeField(auto_now_add=True)
```

Set `PRIVATE_ROOT` to a folder that the web server doesn't serve, so not one in `MEDIA_ROOT`. If the work runs on
another machine than the site, both need to reach it: use the storage of your cloud instead, in a private bucket.

## The work

```python
# shop/work.py
import logging
from datetime import timedelta

from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from backroom import progress

from .documents import as_one_pdf, delivery_note
from .models import Order, PreparedFile

logger = logging.getLogger(__name__)


def prepare_delivery_notes(job_key, user_pk, keys):
    with progress.resume(job_key) as job:
        delete_old_files()
        documents, failed = [], []
        orders = Order.objects.filter(pk__in=keys).order_by("pk")
        for order in job.track(orders.prefetch_related("lines")):
            try:
                documents.append(delivery_note(order))
            except Exception:
                logger.exception("No delivery note for order %s", order.pk)
                failed.append(str(order.pk))
        if not documents:
            job.fail("None of them could be made. Ask the IT desk to look at the log.")
            return
        job.say("Putting them together")
        prepared = PreparedFile(owner_id=user_pk)
        content = ContentFile(as_one_pdf(documents))
        prepared.file.save("delivery-notes.pdf", content)
        message = f"{len(documents)} of {len(keys)} delivery notes are ready."
        if failed:
            message += f" Missing: {', '.join(failed)}."
        job.finish(message, url=reverse("admin:shop_prepared_file", args=[prepared.pk]))


def delete_old_files():
    week = timezone.now() - timedelta(days=7)
    for old in PreparedFile.objects.filter(created__lt=week):
        old.file.delete(save=False)
        old.delete()
```

- **It gets keys, not objects.** A task queue can only pass on simple values, and the work should read what's stored
  when it starts.
- **One bad order doesn't stop the others.** The result says which are missing, and the log says why.
- **Old files go** the next time someone starts a job.

## Start it, and hand over the file

```python
# shop/admin.py
from functools import partial
from threading import Thread

...
from django.db import connection, transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path

...
from backroom import progress

...
from .work import prepare_delivery_notes

...


def run_in_thread(work, *args):
    def run():
        try:
            work(*args)
        finally:
            connection.close()  # Django only closes those of requests.

    Thread(target=run).start()
```

And in the `ModelAdmin`:

```python
# shop/admin.py
    actions = ["delivery_notes", "prepare_delivery_notes"]
...
    @admin.action(description="Prepare delivery notes", permissions=["view"])
    def prepare_delivery_notes(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Delivery notes", total=len(keys))
        args = [job.key, request.user.pk, keys]
        transaction.on_commit(partial(run_in_thread, prepare_delivery_notes, *args))

    def get_urls(self):
        view = self.admin_site.admin_view(self.prepared_file)
        return [
            path("prepared/<int:pk>/", view, name="shop_prepared_file"),
            *super().get_urls(),
        ]

    def prepared_file(self, request, pk):
        prepared = get_object_or_404(PreparedFile, pk=pk, owner=request.user)
        return FileResponse(prepared.file.open(), as_attachment=True)
```

`owner=request.user` is what keeps the file private: others who guess the address find nothing.

## Something better than a thread

A thread needs nothing to install, but its work is lost when the server restarts, and it slows down the pages that the
same process answers. That's fine for a file someone can ask for again. For anything more, pass
`prepare_delivery_notes` to Celery or [Django's own tasks](progress.md#with-what-you-have). Only the line with
`run_in_thread` changes.

## Before you hand it over

- **Someone will start it twice.** Here that makes two files, and nothing worse. If the work sends mail or charges
  a card, store on each order that it's done, and skip those the next time.
- **Work that changes data** should save each object in a transaction of its own. In one big transaction, nobody sees
  the progress until it's over, and one error undoes everything.
- **Memory:** this keeps all documents until the end. Try it with as many as people will really choose.
- **On SQLite,** set [`transaction_mode`](live.md#sqlite) first.
