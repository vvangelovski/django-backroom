# Instant updates

By default, open pages [ask every ten seconds](live.md) whether anything changed. With a
second process that runs the same project, they hear about it within a second instead.

You need Django 4.2 or later, an ASGI server such as uvicorn, and one of these to pass the
news on: PostgreSQL with psycopg 3, or Redis. Your site stays as it is, on Gunicorn, uWSGI
or whatever runs it now.

## How it works

1. Ana saves an order. Your site stores it, then sends "order 7 changed" through PostgreSQL
   or Redis.
2. The live process hears that, and knows which open pages show orders.
3. It tells those pages to look again.
4. Each page asks your site what's new, as it does without a live process.

The live process only ever says "look again". The page then asks an ordinary process, which
checks permissions as always. That's what makes it safe to lose: if it's down, slow or never
starts, pages go back to asking every ten seconds and nobody notices much.

It also means that PostgreSQL or Redis only ever carries the name of a model and the key of
an object, such as `["shop.order", "7", "change"]`. No names, no values.

## PostgreSQL or Redis?

| | PostgreSQL | Redis |
|---|---|---|
| Works with | PostgreSQL as your default database | any database, SQLite and MySQL included |
| Something new to run | no | yes, unless you have it already |
| Install | `psycopg`, version 3 | `redis` |
| Behind PgBouncer | needs [one direct connection](#behind-a-connection-pooler) | doesn't matter |
| Each save costs | one short query | one short message to Redis |

If you're on PostgreSQL, start without Redis. We saw no difference in speed with 50 people
and three saves a second. Take Redis if you run it anyway and your database is behind a
pooler, or if your database is another one.

Django Channels isn't needed. A Redis server that you use for Channels, Celery or your cache
will do, because messages have a channel of their own.

## Setting it up

### 1. Turn it on

These settings are for both processes, so put them where both read them.

With PostgreSQL:

```shell
pip install "psycopg[binary]"
```

```python
BACKROOM = {"LIVE": "stream"}
```

With Redis:

```shell
pip install redis
```

```python
BACKROOM = {
    "LIVE": "stream",
    "LIVE_REDIS": "redis://localhost:6379",
}
```

The address can have a password and more, as in `redis://:password@host:6379`. Use
`rediss://` for an encrypted connection and `unix:///run/redis.sock` for a socket. It's
[what redis-py understands](https://redis.readthedocs.io/en/stable/connections.html#redis.Redis.from_url).
A password belongs in an environment variable, not in the settings file.

`python manage.py check` says so if [something is missing](../reference/checks.md).

### 2. Run the live process

It's your project's ASGI application. If there's no `asgi.py` beside your `wsgi.py`, this is
all of it:

```python
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mysite.settings")
application = get_asgi_application()
```

Any ASGI server runs it. We tried these four:

```shell
uvicorn mysite.asgi:application --port 8001 --timeout-graceful-shutdown 5
daphne -p 8001 mysite.asgi:application
hypercorn -b 127.0.0.1:8001 mysite.asgi:application
gunicorn -k uvicorn_worker.UvicornWorker -b 127.0.0.1:8001 mysite.asgi:application
```

Without its last option, uvicorn waits for every open page before it stops.

One process is enough: see [what it takes](#what-it-takes). It needs the same environment
as your site, above all the same `SECRET_KEY` and the same database. Start it again when you
deploy, like your site.

### 3. Send it one address

Only `live/stream/`, below the address of your admin, goes to the live process. Everything
else stays where it is. For an admin at `/admin/`:

nginx, before the rule for the rest of the site:

```nginx
location /admin/live/stream/ {
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
}
```

Caddy:

```text
example.com {
    reverse_proxy /admin/live/stream/ 127.0.0.1:8001
    reverse_proxy 127.0.0.1:8000
}
```

Apache, with `mod_proxy_http` and its event worker, and before the other `ProxyPass`:

```apache
ProxyPass /admin/live/stream/ http://127.0.0.1:8001/admin/live/stream/ flushpackets=on
```

If your site looks at `X-Forwarded-Proto` or the like, send the same headers here as well.

Anything else in front, such as a load balancer or a CDN, has to pass on an answer bit by bit
and leave a connection open that's quiet for 20 seconds. Most do.

### 4. See whether it works

Open a list in two browsers and save something in one. The other changes within a second or
two. If it takes ten, look at [what may be wrong](#when-it-doesnt-work).

## Examples

### systemd

```ini
[Unit]
Description=Live updates of mysite
After=network.target

[Service]
User=mysite
WorkingDirectory=/srv/mysite
EnvironmentFile=/srv/mysite/.env
ExecStart=/srv/mysite/.venv/bin/uvicorn mysite.asgi:application --port 8001 --timeout-graceful-shutdown 5
Restart=always

[Install]
WantedBy=multi-user.target
```

### Docker Compose

The same image twice, with another command:

```yaml
services:
  web:
    image: mysite
    command: gunicorn mysite.wsgi -b 0.0.0.0:8000
    env_file: .env
  live:
    image: mysite
    command: uvicorn mysite.asgi:application --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 5
    env_file: .env
    restart: always
  redis:  # Not needed with PostgreSQL.
    image: redis:7
```

The proxy then sends `/admin/live/stream/` to `live:8000`.

### If all of your site runs on ASGI

Then there's no second process and nothing to change in the proxy. Set `LIVE` and you're
done. With several worker processes, each one listens for itself.

### On your own computer

`runserver` can't do this part, so pages ask every ten seconds. That's fine for most work. To
try it, run the project with uvicorn instead. It doesn't serve static files, so add
{func}`~django.contrib.staticfiles.urls.staticfiles_urlpatterns` to your URLs.

## Behind a connection pooler

PgBouncer and others that share connections between transactions accept `LISTEN`, but then
nothing ever arrives. So give the live process a direct connection. Add the
database a second time, with its own address, and name it:

```python
DATABASES = {
    "default": {..., "HOST": "pgbouncer", "PORT": 6432},
    "direct": {..., "HOST": "db", "PORT": 5432},
}
BACKROOM = {"LIVE": "stream", "LIVE_DATABASE": "direct"}
```

It's one connection for each live process, however many pages are open. The live process sends
itself a message when it starts to listen, and logs an error if that doesn't arrive.

With Redis, none of this matters.

## What sends the news

Saving or deleting an object does, from any process of your project: the admin, your site, a
task or a command. So do changes to a many-to-many field. It happens after the
transaction, and not at all if that's undone. Models that aren't in the admin send nothing.

After `QuerySet.update()`, `bulk_create()` or SQL of your own, say it yourself. Otherwise,
pages find out when they next ask, within 40 seconds:

```python
from backroom.hints import changed

Order.objects.filter(shipped=None).update(status="late")
changed(Order)  # or changed(order), for one
```

Each saved object costs one short query, or one message to Redis. Think of that before a
script saves a million of them. If your settings read `LIVE` from an environment variable,
start that script with `"poll"`, and it sends nothing.

## Who can listen

Connecting goes through the same login and permission checks as a page. A page can only
listen for what it was allowed to show, which is written on it with a signature. After five
minutes each connection ends and the browser makes a new one, so the checks run again.
In between, someone who was logged out or lost a permission hears "look" at most until their
page next asks, and that request is refused. They never get to see what changed.

In Redis, the channel's name comes from your `SECRET_KEY`. Projects that share a server don't
hear each other, but whoever can log in to that Redis server can read which models and keys
change, and could make pages ask more often. They can't get at anything else.

## What it takes

We had 50 people keep a page open while something was saved three times a second, much more
than in most offices:

- All of them listened through one connection. The live process used 70 MB of memory.
- The site answered 22 requests a second, with half of one processor core. The
  database was busy for 1.5% of the time. PostgreSQL and Redis did equally well.
- With 200 open pages, all of them heard about a change within a tenth of a second.

However often something changes, a page asks at most every two seconds, and less often if
the answer takes the server more than a tenth of a second.

Browsers allow six open connections to a site over HTTP/1.1. Only tabs in view have one, so
that rarely matters. With HTTP/2 it doesn't at all.

## When something breaks

We stopped each part while 50 people had a page open:

| What happens | What people notice |
|---|---|
| The live process is killed | Pages ask every ten seconds. Once it's back, all of them listen again within about ten seconds. |
| It's gone for longer | Pages try it again every minute, and ask meanwhile. |
| Its connection to PostgreSQL or Redis ends | All of them listen again within about ten seconds. |
| PostgreSQL restarts | The same. Requests meanwhile fail as everywhere on your site, and pages try again. |
| Redis is down | Saving works. At most one save in ten seconds waits for Redis, for up to a second. Pages ask every ten seconds. |
| The network between them breaks without a word | Noticed after about a minute. |

A message that gets lost costs nothing but time, because pages that listen also ask every
40 seconds.

## When it doesn't work

The live process logs to `backroom.live`. In the browser, look for `live/stream/` among the
network requests. Its answer says where to look:

`404`
: An ordinary process answered, so the proxy doesn't send this address to the live one. Or
  `LIVE` isn't `"stream"` there, or the database isn't PostgreSQL and `LIVE_REDIS` isn't set.

`403`
: Not logged in for the live process. It may have another `SECRET_KEY`, database or
  cache for its sessions than your site. Or the `Host` header isn't passed on.

`502`
: It isn't running.

`503`
: It can't listen. Its log says why. It tries again after a minute.

`200`, but nothing happens
: Something in front collects the answer instead of passing it on. Or changes are made in a
  way that [sends no news](#what-sends-the-news).

It isn't requested at all
: Your site doesn't have `"stream"` in its settings. Look at `python manage.py check`.
