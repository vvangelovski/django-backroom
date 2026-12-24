"""
Shows how far something is that takes longer than a request::

    from backroom import progress

    @admin.action(description="Recalculate prices")
    def recalculate(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Recalculating prices", total=len(keys))
        transaction.on_commit(lambda: recalculate_prices.delay(job.key, keys))

Whatever does the work, such as a Celery task, says how it's going::

    def recalculate_prices(job_key, keys):
        with progress.resume(job_key) as job:
            for product in job.track(Product.objects.filter(pk__in=keys)):
                ...

We don't run anything ourselves, and don't need to know what does. All it takes is that it
can write to the same database. Only the person who started it sees it.
"""

from datetime import timedelta
from time import monotonic

from django.db.models import F
from django.utils import timezone
from django.utils.crypto import get_random_string

from .models import Progress

__all__ = ["resume", "start"]

SESSION_KEY = "backroom_progress"

# Seconds. More often than this, nobody would see the difference.
WRITE_EVERY = 1
# How often a page asks. Less often for what takes long.
ASK = 2
ASK_SELDOM = 10
# After this without news, the page says so. The process may have been stopped.
SILENCE = 5 * 60
KEEP = timedelta(days=7)
# More than this at once is a mistake.
MOST = 10


class Job:
    """What the work is given, to say how it's going. It never reads the database."""

    def __init__(self, key):
        self.key = key
        self.is_over = False
        self._pending = 0
        self._values = {}
        self._written = None

    def write(self):
        """Store what's new now. The other methods do so at most once a second."""
        values, self._values = self._values, {}
        if self._pending:
            # Several processes may share the work.
            values["done"] = F("done") + self._pending
            self._pending = 0
        self._written = monotonic()
        running = Progress.objects.filter(key=self.key, state=Progress.RUNNING)
        running.update(updated_at=timezone.now(), **values)

    def _changed(self):
        if self._written is None or monotonic() - self._written >= WRITE_EVERY:
            self.write()

    def advance(self, count=1):
        self._pending += count
        self._changed()

    def track(self, things):
        """Go through these, and count each when it's done."""
        for thing in things:
            yield thing
            self.advance()

    def say(self, message, total=None):
        """What it's doing now, for example "Reading the file"."""
        self._values["message"] = str(message)[:500]
        if total is not None:
            self._values["total"] = total
        self._changed()

    def finish(self, message="", url=""):
        """``url`` leads to the result, such as a file to download."""
        self._end(Progress.DONE, message, url)

    def fail(self, message=""):
        self._end(Progress.FAILED, message)

    def _end(self, state, message, url=""):
        self.is_over = True
        self._values.update(state=state, message=str(message)[:500], url=str(url))
        self.write()

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        # The error itself isn't shown, because it may tell what this user shouldn't
        # know. It goes on to whatever reports errors for this project.
        if not self.is_over:
            self.fail() if kind else self.finish()
        return False


def start(request, label, total=None):
    """
    ``total`` is how many steps there are, if that's known. Hand the ``key`` of what this
    returns to whatever does the work.
    """
    now = timezone.now()
    Progress.objects.filter(updated_at__lt=now - KEEP).delete()
    key = get_random_string(32)
    Progress.objects.create(
        key=key,
        user_id=str(request.user.pk),
        label=str(label)[:200],
        total=total,
        started_at=now,
        updated_at=now,
    )
    keys = [*request.session.get(SESSION_KEY, []), key]
    request.session[SESSION_KEY] = keys[-MOST:]
    return Job(key)


def resume(key):
    return Job(key)


# The page


def find(user, keys):
    found = Progress.objects.filter(key__in=keys, user_id=str(user.pk), is_seen=False)
    items = list(found.order_by("started_at", "pk"))
    for item in items:
        silent = (timezone.now() - item.updated_at).total_seconds()
        item.is_silent = item.is_running and silent > SILENCE
    # One with a result to fetch stays until it's closed. Others are like a message.
    over = [item.pk for item in items if not item.is_running and not item.url]
    if over:
        Progress.objects.filter(pk__in=over).update(is_seen=True)
    return items


def for_page(request):
    """What this user has started and hasn't seen the end of."""
    session = getattr(request, "session", None)
    # Without this, each page of the admin would cost a query.
    keys = session.get(SESSION_KEY) if session is not None else None
    if not keys:
        return []
    items = find(request.user, keys)
    left = [item.key for item in items if item.is_running or item.url]
    if left != keys:
        if left:
            session[SESSION_KEY] = left
        else:
            del session[SESSION_KEY]
    return items


def answer(user, note, sent):
    """
    The items for ``live.py``, and the seconds until it's worth asking again. One that
    ended is among them once, and the page keeps it.
    """
    keys = note["progress"]
    if sent.get("close") in keys:
        mine = Progress.objects.filter(key=sent["close"], user_id=str(user.pk))
        mine.update(is_seen=True)
    items = find(user, keys)
    running = [item for item in items if item.is_running]
    if not running:
        return items, 0
    age = min((timezone.now() - item.started_at).total_seconds() for item in running)
    return items, min(max(ASK, age / 30), ASK_SELDOM)
