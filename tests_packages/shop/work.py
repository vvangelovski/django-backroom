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
