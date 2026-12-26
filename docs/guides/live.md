# Live updates

In Django's admin, a page shows how things were when it was opened. If a colleague ships an
order five minutes later, your list still says it's open, until you load the page again. If
you both have the same order open, neither of you knows.

With live updates, open pages keep up by themselves. **They're on from the start**, on any
server and database, once you've run `migrate`. There's nothing else to install, and
[one line turns them off](#turning-it-off). Only on SQLite, seeing who has a form open
[needs a setting](#sqlite).

## What people see

### On a form

![Ana types in a product's form. In Ben's, it says at the top right: Ana is editing this. Once she saves: Ana changed this](../_static/screenshots/live-form-moving.webp)

You open a product that Ana has open too. Beside the title it says "Ana has this open", and
"Ana is editing this" once she has typed something. When she saves, it says that she changed
it, with a link to the stored version.

Nothing in your form moves or changes. What you typed stays, and if you both changed the same
field, [saving asks first](forms.md#when-two-people-edit-the-same-object).

### In a list

![Ana marks an order as shipped. In Ben's list, the same row turns to Shipped and lights up](../_static/screenshots/live-list-moving.webp)

- **A row that changed** shows its new values where it is, and lights up for a moment.
- **New rows** are only offered, as in "1 new. Show". Adding them at once would move what
  you're reading.
- **A row that was deleted,** or no longer fits the filters, turns grey.
- **Rows with boxes to type in** are never redrawn. Changes there are offered too. While something
  you typed isn't saved, *Show* opens a new tab, so it stays.

### On the home page, and while something runs

[Figures and charts](home-page.md#figures-that-update-themselves) on the home page follow the
data. An import or another long job can show [how far it is](progress.md).

## What they aren't

- **Not a way to write together.** You see that Ana is editing, not what she types. Others
  see it once it's saved.
- **Not a lock.** Ana has the product open, and you can still change it.
- **Not what protects your work.** The question when two people changed the same field comes
  with every form, also with live updates off.

## Turning it off

They're off for the whole admin with:

```python
# settings.py
BACKROOM = {
    "LIVE": False,
}
```

Or for one model:

```python
class OrderAdmin(admin.ModelAdmin):
    live = False
```

That's a good idea for a list that costs a lot, or where a column shows something else each
time.

| | Forms and lists | Figures on the home page | Progress of long jobs |
|---|---|---|---|
| `"LIVE": False` | off | off | moves only when a page is opened |
| `live = False` on a `ModelAdmin` | off for that model | on | on |
| `"HOME_REFRESH": None` | on | off | on |

## Ten seconds, or at once

There are two ways for a page to find out what's new. `LIVE` chooses:

| | Asking | Hearing about it |
|---|---|---|
| Setting | `"poll"`, the default | `"stream"` |
| How soon | within ten seconds | within a second |
| What it takes | nothing | an ASGI process beside your site, and PostgreSQL or Redis |
| Django | 2.2 or later | 4.2 or later |
| Database | any. On SQLite, [who has a form open needs a setting](#sqlite) | any with Redis, or PostgreSQL by itself |

Start with the first. The second builds on it and [has a guide of its
own](instant-updates.md). The rest of this page is about how it works.

## How asking works

A page sends a small `POST` request to `live/`, below the address of your admin. It says
which page it is and what it shows, and the answer holds only what's different, often
nothing at all.

| What's open | Asks every |
|---|---|
| A list or a form | 10 seconds |
| The same, while it [hears about changes](instant-updates.md) | 40 seconds |
| A form with something typed in it, in a tab in the background | 60 seconds |
| Any other tab in the background | never, until someone looks at it |
| The home page, with figures of yours | 30 seconds, or what [`HOME_REFRESH`](../reference/settings.md#home_refresh) says |
| Something that's [in progress](progress.md) | 2 seconds, up to 10 when it takes long |

If answers are slow, it asks less often: one page takes at most a fiftieth of the time of
one server process. Pop-ups and lists of more than 500 rows don't take part.

### What it costs

We had 50 people keep a page open, 30 of them a list and 20 a form, while something was
saved every five seconds. That was on PostgreSQL, with three Gunicorn processes:

- 5 requests a second, answered in 20 to 40 milliseconds.
- 48 short queries a second, about ten for each request. Half of them are Django's own, for
  the session, the user and the permissions. The database was busy for 0.3% of the time.
- A tenth of one processor core.

A list costs about as much as opening it again without its filters and counts. If one of
yours is slow to open, see [what makes lists slow](../project/speed.md#if-your-lists-are-slow), or [turn this off for it](#turning-it-off).

### When something goes wrong

Nothing a page does here can get in the way of someone's work:

- **No connection, or the server is down.** The page tries again after 30 seconds, then
  after one minute, two, four and from then on every five. It never gives up, so pages
  carry on by themselves after a deployment.
- **Logged out, or not allowed any more.** The page stops asking and stays as it is. The next
  thing they do says what's wrong.
- **The table is missing** because `migrate` hasn't run. Who else has a form open isn't
  shown. The rest works.

## Who sees what

Every answer goes through the permissions, `get_queryset()` and filters that the page itself
goes through, each time. Only people who may change an object are named, and only to people
who may open it. Names are the full name of the account, or else its user name.

Asking doesn't keep anyone logged in, not even with
{setting}`SESSION_SAVE_EVERY_REQUEST`. A page stops after 15 minutes without a key or the
mouse, or what [`LIVE_IDLE`](../reference/settings.md#live_idle) says, and carries on when someone is back. That's also what limits a package with a timeout
of its own, which may count these requests to `live/` as activity. If it can leave out an
address, leave out that one. The same goes for middleware that records or counts every `POST`.

## SQLite

Who has a form open is only recorded, and shown, if SQLite's transactions are set to
`IMMEDIATE`. Everything else on this page works without:

```python
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {"transaction_mode": "IMMEDIATE"},
    }
}
```

The setting is new in Django 5.1. On older versions with SQLite, who has a form open
isn't shown.

[Django's default](inv:django:std:label#sqlite-transaction-behavior) lets a save fail with
"database is locked" when anything else is written at the same moment. That's worth changing
for any site with more than one user, and it's why Backroom doesn't add to the writing
without it.
