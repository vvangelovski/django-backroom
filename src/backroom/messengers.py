"""
How one process tells all others that something changed: PostgreSQL's LISTEN and NOTIFY,
or publishing in Redis. See ``hints.py``, which decides what's said.
"""

import socket
from functools import lru_cache

from django.db import connections
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_str

from . import conf

CHANNEL = "backroom"

# Seconds. The operating system notices by itself when the other side is gone without a
# word, as after a power cut or behind a firewall, but by default only after two hours.
KEEPALIVE = {"idle": 30, "interval": 10, "count": 3}


class Postgres:
    """Needs nothing else to run. Messages belong to one database."""

    package = "psycopg"
    advice = (
        "If the database is behind a connection pooler, set "
        "BACKROOM['LIVE_DATABASE'] to one that isn't."
    )

    def is_possible(self):
        return connections["default"].vendor == "postgresql"

    def send(self, message):
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT pg_notify(%s, %s)", [CHANNEL, message])

    async def listen(self, pause):
        """
        First None, once it's listening. Then each message, and None again whenever
        there was none for ``pause`` seconds.
        """
        import psycopg

        params = connections[conf.get("LIVE_DATABASE")].get_connection_params()
        for name in ("cursor_factory", "context", "autocommit"):
            params.pop(name, None)
        for name, value in KEEPALIVE.items():
            params.setdefault(f"keepalives_{name}", value)
        connection = await psycopg.AsyncConnection.connect(**params, autocommit=True)
        async with connection:
            await connection.execute(f"LISTEN {CHANNEL}")
            yield None
            while True:
                async for notice in connection.notifies(timeout=pause):
                    yield notice.payload
                yield None


class Redis:
    """For any database. Messages belong to one ``SECRET_KEY``."""

    package = "redis"
    advice = "Look at BACKROOM['LIVE_REDIS']."

    def is_possible(self):
        return True

    def send(self, message):
        redis_client(conf.get("LIVE_REDIS")).publish(channel(), message)

    async def listen(self, pause):
        import redis.asyncio

        client = redis.asyncio.Redis.from_url(
            conf.get("LIVE_REDIS"), **redis_options(redis.asyncio.retry.Retry)
        )
        # Closing the connection is up to us, also if something fails in between.
        try:
            subscription = client.pubsub()
            try:
                await subscription.subscribe(channel())
                # Its answer to that.
                await subscription.get_message(timeout=pause)
                yield None
                while True:
                    message = await subscription.get_message(timeout=pause)
                    yield force_str(message["data"]) if message else None
            finally:
                await subscription.aclose()
        finally:
            await client.aclose()


def import_error(name):
    """Why a package can't be used: it's missing, or something in it doesn't work here."""
    try:
        __import__(name)
    except ImportError as error:
        return error
    return None


def channel():
    """
    Redis has the same channels in all its numbered databases, so projects that share a
    server would hear each other.
    """
    return f"{CHANNEL}:{salted_hmac('backroom.messengers', '').hexdigest()[:12]}"


def redis_options(retry):
    from redis.backoff import NoBackoff

    names = {
        "idle": "TCP_KEEPIDLE",
        "interval": "TCP_KEEPINTVL",
        "count": "TCP_KEEPCNT",
    }
    return {
        # Someone is waiting for their save.
        "socket_connect_timeout": 1,
        "socket_keepalive": True,
        "socket_keepalive_options": {
            getattr(socket, constant): KEEPALIVE[name]
            for name, constant in names.items()
            if hasattr(socket, constant)
        },
        # It would connect again by itself, and nobody would know what was missed.
        "retry": retry(NoBackoff(), 0),
    }


@lru_cache(maxsize=None)
def redis_client(url):
    """It keeps connections for later, and works from several threads."""
    import redis
    from redis.retry import Retry

    return redis.Redis.from_url(url, socket_timeout=1, **redis_options(Retry))


def current():
    return Redis() if conf.get("LIVE_REDIS") else Postgres()
