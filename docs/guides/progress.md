# Progress of long work

Some actions take longer than anyone should wait for a page: an import, a
thousand invoices, prices from a supplier. Backroom shows whoever started one how far it
is, on every page they open, and says when it's done.

![Someone starts a check of products. A strip above the list counts up to 20 and then shows the result](../_static/screenshots/progress-moving.webp)

[A recipe](long-jobs.md) has all the code of one such job, from the button to the file it makes. This page explains the
parts.

It doesn't run anything for you. Use what you have, be it Celery, Django's own tasks, a
command or a thread. All it takes is that the work can write to the same database, and that
`migrate` has run.

## Two steps

Start it where the user asks for it, for example in an action:

```python
from django.db import transaction

from backroom import progress


class ProductAdmin(admin.ModelAdmin):
    actions = ["fetch_prices"]

    @admin.action(description="Fetch prices", permissions=["change"])
    def fetch_prices(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Fetching prices", total=len(keys))
        transaction.on_commit(lambda: tasks.fetch_prices.delay(job.key, keys))
```

Then say how it's going, where the work is done:

```python
from celery import shared_task

from backroom import progress


@shared_task
def fetch_prices(job_key, keys):
    with progress.resume(job_key) as job:
        for product in job.track(Product.objects.filter(pk__in=keys)):
            product.unit_price = supplier.price_of(product)
            product.save()
        job.finish(f"{len(keys)} prices are up to date.")
```

This example uses Celery. [Other ways](#with-what-you-have) are below. `job.key` is a string, so
any of them can pass it on.
{func}`~django.db.transaction.on_commit` matters: actions run in a transaction, and until
that ends the work wouldn't find what it's looking for.

This works in bulk actions, [buttons for one object](actions.md) and views of your own, as
long as the user comes back to a page of the admin.

## What you can say

`progress.start(request, label, total=None)`
: Creates a job, and shows it to this user. `total` is how many steps there are. Without it, the
  bar only shows that something is going on.

`progress.resume(key)`
: Finds that job again, in the process that does the work. Several processes can share the work,
  and each counts its own part.

`job.track(things)`
: Loops over `things`, and counts each one when it's done.

`job.advance(count=1)`
: Counts by hand.

`job.say(message, total=None)`
: What it's doing right now, such as "Reading the file". Also for a total that wasn't known
  at the start.

`job.finish(message="", url="")`
: It's done. With a `url`, there's a link to the result, for example a file to download, and
  it stays until the user closes it.

`job.fail(message="")`
: It didn't work out. Say what they can do about it.

`job.write()`
: Stores the count now. The others do so at most once a second, so call this if you
  stop counting without finishing, as when several processes share the work.

At the end of the `with` block, the job is marked as finished if you haven't done that yourself.
If there's an error in the block, the user reads that it went wrong. They don't see the error itself, because it could tell them something they
shouldn't know. The error is still raised, so your task queue handles it as usual.

## With what you have

### Django's own tasks

New in Django 6.0:

```python
from django.tasks import task


@task
def fetch_prices(job_key, keys):
    with progress.resume(job_key) as job:
        ...
```

Start it with `fetch_prices.enqueue(job.key, keys)`.

### A thread

If you have no task queue and can live with work being lost when the server restarts:

```python
from threading import Thread

from django.db import connection, transaction


def fetch_prices(job_key, keys):
    try:
        with progress.resume(job_key) as job:
            ...
    finally:
        connection.close()  # Django only closes those of requests.


thread = Thread(target=fetch_prices, args=[job.key, keys])
transaction.on_commit(thread.start)
```

The example shop does it like this, in `examples/shop/shop/work.py`. On SQLite, set
[`transaction_mode`](live.md#sqlite) first, or saves by others can fail meanwhile.

### A command that runs every few minutes

Store the key with the work that's waiting, and `resume()` it in the command.

## Who sees it

Only the person who started it, in the browser they started it in. Closing the tab changes
nothing: the progress is on the next page they open.

The page asks every two seconds, and less often when it takes long. With
[`LIVE`](../reference/settings.md#live) set to `False` it doesn't ask, and each page they open
shows how far it is. If nothing was heard for five minutes, it says so, because the process may
have been stopped. What Backroom stored about a job is deleted after a week.

## Two things to know

- **Not in one big transaction.** What the work writes, its progress included, is only visible
  to others once its transaction ends. Use one for each step instead.
- **There's no button to cancel.** Only your code can know what's safe to leave half done.
