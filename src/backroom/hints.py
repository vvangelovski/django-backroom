"""
Tells open pages to ask right away, instead of in a few seconds. Optional.

With ``BACKROOM["LIVE"] = "stream"``, saving an object sends a message through PostgreSQL
or Redis, see ``messengers.py``. A second process runs the same project with ASGI and passes these on to the
browsers, over one connection for each tab that's in view.

It only ever says "look again". The page then asks an ordinary process, which checks
permissions as always, see ``live.py``. So nothing is lost if this process is down: pages
go back to asking every few seconds.
"""

import asyncio
import json
import logging
import secrets
from contextlib import suppress
from functools import partial
from time import monotonic

import django
from django.core import checks, signing
from django.db import connections, models, transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.http import HttpResponse, StreamingHttpResponse

from . import compat, conf, messengers, older

logger = logging.getLogger("backroom.live")

SALT = "backroom.hints"
# PostgreSQL refuses a message of 8000 bytes.
MAX_KEY = 1000

# Seconds. Proxies close a connection that's silent for a minute.
PULSE = 20
# After this the browser connects again, so that a lost login or permission counts.
LIFETIME = 300
# Before trying again after that failed: to listen, and to send through Redis.
REST = 60
SEND_REST = 10
TIMEOUT = 5
# After a restart all browsers come back at once. Each has to be let in first, which
# takes a connection to the database for a moment.
AT_ONCE = 4


def is_on():
    return (
        conf.get("LIVE") == "stream"
        and messengers.current().is_possible()
        # Older ones can't send a response bit by bit from an async view.
        and django.VERSION >= (4, 2)
    )


# Sending


def connect():
    if conf.get("LIVE") != "stream":
        return
    post_save.connect(saved, dispatch_uid="backroom.saved")
    post_delete.connect(saved, dispatch_uid="backroom.deleted")
    m2m_changed.connect(relations_changed, dispatch_uid="backroom.relations")


def saved(sender, instance, using, raw=False, **kwargs):
    if not raw:
        announce(instance, using=using)


def relations_changed(sender, instance, action, using, **kwargs):
    if action.startswith("post_"):
        announce(instance, using=using)


def announce(what, using=None):
    """See ``live.changed()``."""
    if not is_on():
        return
    is_object = isinstance(what, models.Model)
    model = what._meta.concrete_model
    key = str(what.pk) if is_object else None
    for part in [model, *model._meta.get_parent_list()]:
        if compat.is_registered(part):
            # Not inside the transaction, although PostgreSQL would wait as well: before
            # version 19, those that notify are committed one at a time.
            transaction.on_commit(
                partial(send, part._meta.label_lower, key), using=using, robust=True
            )


class Sender:
    """If Redis is down, only one save in ten seconds has to wait for finding that out."""

    failed_at = None

    def send(self, message):
        messenger = messengers.current()
        if self.failed_at and monotonic() - self.failed_at < SEND_REST:
            return
        try:
            messenger.send(message)
            self.failed_at = None
        except Exception:
            if isinstance(messenger, messengers.Redis):
                self.failed_at = monotonic()
            raise


sender = Sender()


def send(label, key, kind="change"):
    """Never lets a save fail. Pages that miss a hint ask by themselves later."""
    if not is_on():
        return
    if key is not None and len(key) > MAX_KEY:
        key = None
    try:
        sender.send(json.dumps([label, key, kind]))
    except Exception:
        logger.exception("Could not tell open pages about a change.")


# Listening


def sign(user, model, key):
    """What a page may listen for. It was allowed to be shown."""
    note = [str(user.pk), model._meta.concrete_model._meta.label_lower, key]
    return older.sign_object(SALT, note)


class Hub:
    """One connection for all the browsers of this process."""

    def __init__(self):
        self.events = {}
        self.task = None
        self.ready = None
        self.failed_at = None
        self.door = asyncio.Semaphore(AT_ONCE)

    async def join(self, topic):
        """An event that's set for each hint, or None if there's no connection."""
        if self.failed_at and monotonic() - self.failed_at < REST:
            return None
        if self.task is None or self.task.done():
            self.ready = asyncio.get_running_loop().create_future()
            self.task = asyncio.create_task(self.listen(self.ready))
        if not await asyncio.shield(self.ready):
            return None
        event = asyncio.Event()
        event.is_over = False
        self.events[event] = topic
        return event

    def leave(self, event):
        self.events.pop(event, None)
        if not self.events and self.task:
            self.task.cancel()
            self.task = None

    async def listen(self, ready):
        messenger = messengers.current()
        messages = messenger.listen(TIMEOUT)
        try:
            await messages.__anext__()
            # A pooler such as PgBouncer accepts LISTEN, and then nothing ever comes.
            test = json.dumps(["", None, secrets.token_hex(8)])
            await older.sync_to_async(self.say)(messenger, test)
            async for message in messages:
                if message is not None:
                    self.pass_on(message)
                if ready.done():
                    continue
                if message is None:
                    raise RuntimeError(
                        f"A test message didn't arrive. {messenger.advice}"
                    )
                if message == test:
                    self.failed_at = None
                    ready.set_result(True)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # If it worked until now, the other side has probably just been restarted.
            # Browsers are back in a few seconds, and the first one tries it.
            if not ready.done():
                self.failed_at = monotonic()
            logger.error("Not listening for changes, so pages ask instead. %s", error)
        finally:
            if not ready.done():
                ready.set_result(False)
            for event in self.events:
                event.is_over = True
                event.set()
            await messages.aclose()

    def say(self, messenger, message):
        try:
            messenger.send(message)
        finally:
            close_connections()

    def pass_on(self, payload):
        with suppress(ValueError):
            label, key, kind = json.loads(payload)
            for event, (wanted, wanted_key) in self.events.items():
                if wanted != label:
                    continue
                if wanted_key is None and kind == "presence":
                    continue
                if wanted_key is None or key is None or wanted_key == key:
                    event.set()


# One for each event loop, which is one for each process outside of tests.
hubs = {}


def close_connections():
    """
    Django keeps the connection of a request until the answer is complete, which is
    minutes here. There would be one for each open tab.
    """
    for connection in connections.all(initialized_only=True):
        if not connection.in_atomic_block:
            connection.close()


async def stream(request, check):
    """``check`` returns what this user may listen for, or a response that says no."""
    if not older.is_asgi(request) or not is_on():
        # An ordinary process would be busy with this for as long as it's open.
        return HttpResponse(status=404)
    hub = hubs.setdefault(asyncio.get_running_loop(), Hub())
    async with hub.door:
        try:
            allowed = await older.sync_to_async(check)(request)
        finally:
            await older.sync_to_async(close_connections)()
    if isinstance(allowed, HttpResponse):
        return HttpResponse(status=403)
    event = await hub.join(allowed)
    if event is None:
        return HttpResponse(status=503)
    response = StreamingHttpResponse(
        messages(hub, event), content_type="text/event-stream"
    )
    response["Cache-Control"] = "no-store"
    # Or nginx would keep the messages until it has enough of them.
    response["X-Accel-Buffering"] = "no"
    return response


async def messages(hub, event):
    ends = monotonic() + LIFETIME
    try:
        pause = secrets.randbelow(5000) + 2000
        yield f"retry: {pause}\n\nevent: ready\ndata:\n\n"
        while monotonic() < ends and not event.is_over:
            try:
                await asyncio.wait_for(event.wait(), PULSE)
            except asyncio.TimeoutError:
                yield ":\n\n"
                continue
            event.clear()
            if not event.is_over:
                yield "event: look\ndata:\n\n"
    finally:
        hub.leave(event)


def read(user, text):
    try:
        user_key, label, key = older.unsign_object(SALT, str(text))
    except (signing.BadSignature, ValueError):
        return None
    return (label, key) if user_key == str(user.pk) else None


def check_stream(app_configs, **kwargs):
    value = conf.get("LIVE")
    if value not in ("poll", "stream", False, None):
        return [
            checks.Error(
                "BACKROOM['LIVE'] must be 'poll', 'stream' or False.",
                id="backroom.E008",
            )
        ]
    if value != "stream":
        return []
    package = messengers.current().package
    error = messengers.import_error(package)
    if error or not is_on():
        is_missing = isinstance(error, ModuleNotFoundError) and error.name == package
        needs = (
            "the package redis"
            if conf.get("LIVE_REDIS")
            else "PostgreSQL with psycopg 3, or LIVE_REDIS,"
        )
        return [
            checks.Warning(
                f"BACKROOM['LIVE'] is 'stream', which needs {needs} and Django 4.2 or "
                "later. Pages ask for changes every few seconds instead.",
                hint=(
                    f"{package} is installed, but importing it fails: {error}"
                    if error and not is_missing
                    else None
                ),
                id="backroom.W006",
            )
        ]
    return []
