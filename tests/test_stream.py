"""
Instant updates, which need PostgreSQL or Redis. Run with ``tox -e postgres``, and with
``REDIS_URL`` set for those with Redis.
"""

import asyncio
import os
from contextlib import suppress
from unittest import mock, skipUnless

from django.contrib.auth.models import Permission, User
from django.db import connection, transaction
from django.test import Client, TransactionTestCase, override_settings
from shop.models import Customer, Order

from backroom import hints, live, messengers
from backroom.older import sync_to_async

from . import since

LIVE = {"LIVE": "stream"}


REDIS = os.environ.get("REDIS_URL")


class StreamTests:
    def setUp(self):
        self.user = User.objects.create_superuser("root", password="pw")
        self.order = Order.objects.create(customer=Customer.objects.create(company="A"))
        signals = [hints.post_save, hints.post_delete, hints.m2m_changed]
        before = [list(signal.receivers) for signal in signals]
        hints.connect()

        def restore():
            for signal, receivers in zip(signals, before):
                signal.receivers = receivers
                signal.sender_receivers_cache.clear()

        self.addCleanup(restore)
        self.addCleanup(hints.hubs.clear)
        self.addCleanup(setattr, hints.sender, "failed_at", None)

    async def listen(self, model=Order, key=None, user=None):
        from django.test import AsyncClient  # New in Django 3.1.

        client = AsyncClient()
        await sync_to_async(client.force_login)(user or self.user)
        topic = hints.sign(self.user, model, key)
        return await client.get("/admin/live/stream/", {"topic": topic})

    async def hears(self, stream, seconds=0.5):
        """Whether it says to look again."""
        try:
            message = await asyncio.wait_for(stream.__anext__(), seconds)
        except asyncio.TimeoutError:
            return False
        return b"look" in message

    async def open(self, *args, **kwargs):
        response = await self.listen(*args, **kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "text/event-stream")
        stream = response.streaming_content.__aiter__()
        self.assertIn(b"ready", await stream.__anext__())
        return stream

    async def test_what_a_list_hears(self):
        def change(function):
            return sync_to_async(function)()

        for function, hears in [
            (self.order.save, True),
            (lambda: live.changed(Order), True),
            (lambda: Customer.objects.create(company="B"), False),
            (lambda: hints.send("shop.order", "1", "presence"), False),
            (lambda: Order.objects.filter(pk=self.order.pk).first().delete(), True),
        ]:
            stream = await self.open()
            await change(function)
            self.assertEqual(await self.hears(stream), hears)
            await stream.aclose()

    async def test_what_a_form_hears(self):
        for key, kind, hears in [
            ("56", "change", True),
            ("56", "presence", True),
            (None, "change", True),
            ("57", "change", False),
        ]:
            stream = await self.open(key="56")
            await sync_to_async(hints.send)("shop.order", key, kind)
            self.assertEqual(await self.hears(stream), hears)
            await stream.aclose()

    async def test_only_after_the_transaction(self):
        stream = await self.open()

        @sync_to_async
        def save(fails):
            with suppress(ZeroDivisionError), transaction.atomic():
                self.order.save()
                if fails:
                    raise ZeroDivisionError

        await save(fails=True)
        self.assertFalse(await self.hears(stream))
        stream = await self.open()
        await save(fails=False)
        self.assertTrue(await self.hears(stream))
        await stream.aclose()

    async def test_nobody_else_can_listen(self):
        other = await sync_to_async(User.objects.create_superuser)("ana", password="pw")
        self.assertEqual((await self.listen(user=other)).status_code, 403)
        await User.objects.aupdate(is_staff=False)
        self.assertEqual((await self.listen()).status_code, 403)

    async def test_permission_was_taken_away(self):
        def change():
            User.objects.filter(pk=self.user.pk).update(is_superuser=False)
            user = User.objects.get()
            may_view = Permission.objects.get(codename="view_order")
            user.user_permissions.add(may_view)
            yield 200
            user.user_permissions.remove(may_view)
            yield 403

        steps = change()
        for _ in range(2):
            status = await sync_to_async(next)(steps)
            self.assertEqual((await self.listen()).status_code, status)

    async def test_one_connection_for_everyone(self):
        streams = [await self.open() for _ in range(3)]
        (hub,) = hints.hubs.values()
        self.assertEqual(len(hub.events), 3)
        for stream in streams:
            # What happens when a browser goes away.
            await self.hears(stream, 0.01)
        self.assertEqual(hub.events, {})
        self.assertIsNone(hub.task)

    async def test_the_connection_ends(self):
        stream = await self.open()
        with self.assertLogs("backroom.live", "ERROR"):
            await sync_to_async(self.end)()
            # The browser then connects again, and meanwhile asks by itself.
            self.assertEqual([part async for part in stream], [])
        # It was most likely a restart, so there's no need to wait.
        stream = await self.open()
        await sync_to_async(self.order.save)()
        self.assertTrue(await self.hears(stream))
        await stream.aclose()

    async def test_messages_that_never_arrive(self):
        with mock.patch.object(hints, "TIMEOUT", 0.2), mock.patch.object(
            self.messenger, "send"
        ), self.assertLogs("backroom.live", "ERROR") as logs:
            self.assertEqual((await self.listen()).status_code, 503)
        self.assertIn(self.advice, logs.output[0])
        # Not for each browser that asks.
        self.assertEqual((await self.listen()).status_code, 503)

    async def test_a_quiet_time(self):
        with mock.patch.object(hints, "TIMEOUT", 0.05):
            stream = await self.open()
            await asyncio.sleep(0.3)
            await sync_to_async(self.order.save)()
            self.assertTrue(await self.hears(stream))
            await stream.aclose()

    def test_an_ordinary_process_refuses(self):
        client = Client()
        client.force_login(self.user)
        self.assertEqual(client.get("/admin/live/stream/").status_code, 404)

    def test_a_save_never_fails_because_of_this(self):
        with mock.patch.object(
            hints.json, "dumps", side_effect=ValueError
        ), self.assertLogs("backroom.live", "ERROR"):
            self.order.save()

    def test_models_without_an_admin_send_nothing(self):
        with mock.patch.object(hints, "send") as send:
            Client().force_login(self.user)
        labels = {call.args[0] for call in send.call_args_list}
        # Logging in notes the time on the user.
        self.assertEqual(labels, {"auth.user"})


@since(4, 2)
@skipUnless(connection.vendor == "postgresql", "Needs PostgreSQL.")
@override_settings(BACKROOM=LIVE)
class PostgresTests(StreamTests, TransactionTestCase):
    messenger = messengers.Postgres
    advice = "LIVE_DATABASE"

    def end(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE query LIKE 'LISTEN%%' AND datname = current_database()"
            )


@since(4, 2)
@skipUnless(REDIS, "Needs REDIS_URL.")
@override_settings(BACKROOM={**LIVE, "LIVE_REDIS": REDIS})
class RedisTests(StreamTests, TransactionTestCase):
    messenger = messengers.Redis
    advice = "LIVE_REDIS"

    def end(self):
        messengers.redis_client(REDIS).client_kill_filter(_type="pubsub")

    def test_projects_do_not_hear_each_other(self):
        ours = messengers.channel()
        with override_settings(SECRET_KEY="another"):
            self.assertNotEqual(messengers.channel(), ours)

    @override_settings(BACKROOM={**LIVE, "LIVE_REDIS": "redis://127.0.0.1:1"})
    def test_not_every_save_waits_for_a_server_that_is_down(self):
        with mock.patch.object(
            messengers.Redis, "send", side_effect=ConnectionError
        ) as send, self.assertLogs("backroom.live", "ERROR"):
            self.order.save()
            self.order.save()
        send.assert_called_once()
