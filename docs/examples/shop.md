# The shop

A small wholesaler's shop with products, customers and orders. It's the quickest way to see
Backroom, and most pictures in the guides come from it. The same `admin.py` also runs in Django's
admin, so you can compare the two.

![The home page of the shop, with figures, charts and a table](../_static/screenshots/home.webp)

## Start it

In [the folder and virtual environment](index.md#set-up-once) that all examples share, create the
database, fill it and make an account for yourself:

```sh
python manage.py migrate
python manage.py seed_shop
python manage.py createsuperuser
python manage.py runserver
```

| Address | What's there |
| --- | --- |
| <http://localhost:8000/admin/> | The shop in Backroom |
| <http://localhost:8000/django-admin/> | The same `admin.py` and the same data in Django's admin |

When you [try Backroom in your own project](../guides/moving-over.md#try-it-beside-djangos-admin), it's the
other way round: `/admin/` stays Django's for the time being.

Log in to both with the account you just made. There's nothing at <http://localhost:8000/>
itself. The products have drawn pictures, so you don't need any files of your own.

## Compare one save

This shows that a change made in Backroom is an ordinary change to your data:

1. Open the newest order, *Order 60*, in [Backroom](http://localhost:8000/admin/shop/order/60/change/), and in
   another tab in [Django's admin](http://localhost:8000/django-admin/shop/order/60/change/). Both show the same
   quantities.
2. In Backroom, add one to the first quantity and press *Save*. The list opens and says that the order was
   changed. It may also warn about stock or drafts, which is the shop's own code in `save_related()`.
3. Reload the tab with Django's admin. The first quantity is the new one, and everything else is as it was.
4. Press *History* there. It names the one line that you changed.

## Two people at once

1. Under *Users*, add someone. After the first save, tick *Staff status* and *Superuser
   status*, and save again.
2. Log in as them in a private window, or in another browser. Two tabs of one browser share a
   login.
3. Open the same order in both, and change a quantity in one. Within about ten seconds, the
   other says who is editing. This needs Django 5.1 or newer, [because of
   SQLite](../guides/live.md#sqlite).
4. Save there. Then change the same quantity in the other, and save that too. Nothing is saved yet: the
   form comes back with the quantity that's stored now, and only replaces it if you save again.
5. Do the same with two different boxes, such as the date in *Required* and a quantity. Both changes are
   kept, and a message says what the other person changed.

## What to try

**Compare.** Open *Orders* in both admins. The code behind them is one class, `OrderAdmin` in
`examples/shop/shop/admin.py`. The coloured labels and the buttons in Backroom are options in it.

**Find something.** Press Ctrl K, or ⌘ K on a Mac, type "smoked" and press Enter.

**Open a row.** In *Orders*, the arrow at the start of a row shows the order's lines. *Mark as
shipped* is only on orders that are still open.

**Fields that come and go.** Open an order and choose *Refunded*. A box for the reason appears.

**A long job.** In *Products*, tick a few, choose *Check selected products* and press *Run*. A
strip at the top says how far it is, also when you go to another page.

**Someone who may do less.** Give an account *Staff status* and a few permissions in place of
*Superuser status*, and see what they get.

**Pages with Turbo and Stimulus.** *Desk orders* has all the examples from
[that guide](../guides/turbo.md), such as a board with cards to drag.

![Someone else marks an order as shipped, and the row changes in the open list](../_static/screenshots/live-list-moving.webp)

## Where the code is

| File | What's in it |
| --- | --- |
| `examples/shop/shop/admin.py` | The `ModelAdmin` classes, with actions, filters, tabs and conditional fields |
| `examples/shop/shop/dashboard.py` | The figures and charts on the home page |
| `examples/shop/shop/work.py` | The long job |
| `examples/shop/config/settings.py` | The colour and the menu, in `BACKROOM` at the end |
| `examples/shop/config/urls.py` | Both admins, side by side |
| `examples/shop/desk/` | The examples with Turbo and Stimulus |

Change something and reload the page. Try another `ACCENT` first: it's one line.

These settings are for your own computer only. `DEBUG` is on, and the `SECRET_KEY` is in the
repository.

To put the shop on the internet for others to try, see
[the shop as a public demo](https://github.com/vvangelovski/django-backroom/blob/main/examples/shop/demo/README.md).
It has settings of its own, one account that everyone shares, and runs in containers with Podman.

## Start again

The database is `examples/shop/db.sqlite3`, and uploaded pictures are in `examples/shop/media`.
Stop the server and delete both, then run `migrate`, `seed_shop` and `createsuperuser` once more.

To use PostgreSQL instead, install `psycopg[binary]` and set `PGDATABASE` before each command.
The other variables of PostgreSQL, such as `PGHOST` and `PGUSER`, work too:

```sh
createdb shop
export PGDATABASE=shop
python manage.py migrate
```
