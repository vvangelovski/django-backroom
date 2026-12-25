"""Millions of readings as a file. A real site would hand this to a task queue."""

import csv
import gzip
import secrets
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.db import connection
from django.http import FileResponse, Http404
from django.urls import reverse
from django.utils import timezone

from backroom import progress

FOLDER = Path(settings.MEDIA_ROOT) / "exports"
SALT = "chain.exports"
# Seconds. The link stops working after a day.
KEEP = 24 * 60 * 60


def write(job_key, readings, user_pk):
    """One line for each reading, compressed while it's written."""
    try:
        with progress.resume(job_key) as job:
            FOLDER.mkdir(parents=True, exist_ok=True)
            clear()
            name = f"{secrets.token_hex(16)}.csv.gz"
            with gzip.open(FOLDER / name, "wt", newline="", encoding="utf-8") as file:
                rows = csv.writer(file)
                rows.writerow(
                    ["Time", "Place", "Sensor", "Serial number", "°C", "Outside"]
                )
                values = readings.values_list(
                    "at",
                    "sensor__place__name",
                    "sensor__name",
                    "sensor__serial",
                    "value",
                    "is_outside",
                )
                count = 0
                for at, *names, value, is_outside in values.iterator(chunk_size=5000):
                    outside = "yes" if is_outside else ""
                    when = timezone.localtime(at).isoformat(timespec="seconds")
                    rows.writerow([when, *map(as_text, names), value, outside])
                    count += 1
                    if count % 5000 == 0:
                        job.advance(5000)
            # Only for whoever asked, even if the link is passed on.
            token = signing.dumps([name, user_pk], salt=SALT)
            job.finish(
                f"{count:,} readings are ready.",
                url=reverse("admin:chain_reading_download", args=[token]),
            )
    finally:
        connection.close()


def as_text(value):
    """A name such as "=1+1" would be a formula in a spreadsheet."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def clear():
    """Files whose link doesn't work any more."""
    old = timezone.now().timestamp() - KEEP
    for file in FOLDER.glob("*.csv.gz"):
        if file.stat().st_mtime < old:
            file.unlink(missing_ok=True)


def send(request, token):
    try:
        name, user_pk = signing.loads(token, salt=SALT, max_age=KEEP)
    except signing.BadSignature as error:
        raise Http404 from error
    file = FOLDER / name
    if user_pk != request.user.pk or not file.exists():
        raise Http404
    response = FileResponse(
        file.open("rb"),
        as_attachment=True,
        filename="readings.csv",
        content_type="text/csv; charset=utf-8",
    )
    # The browser unpacks it, so that it opens in a spreadsheet right away.
    response["Content-Encoding"] = "gzip"
    return response
