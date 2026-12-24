# Run the example project

The repository has a small wholesaler's shop with products, customers and orders. It's the
quickest way to see Backroom, and nearly all pictures in this documentation come from it. A
[second example](#the-example-with-maps) has maps.

## Start it

You need Git, and Python 3.12 or newer for the newest Django. An older Python gets an older
Django, which works too. The database is a file, so there's no server to set up.

```sh
git clone https://github.com/vvangelovski/django-backroom.git
cd django-backroom
python -m venv .venv
source .venv/bin/activate
pip install -e . Pillow
```

On Windows, the fourth line is `.venv\Scripts\activate`. Pillow is for the products' pictures.
If you use [uv](https://docs.astral.sh/uv/), `uv venv` and `uv pip install -e . Pillow` do the
same.

Create the database, fill it and make an account for yourself:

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

Log in to both with the account you just made. There's nothing at <http://localhost:8000/>
itself.

## What to try

**Compare.** Open *Orders* in both admins. The code behind them is one class, `OrderAdmin` in
`example/shop/admin.py`.

**Find something.** Press Ctrl K, or ⌘ K on a Mac, type "smoked" and press Enter.

**Open a row.** In *Orders*, the arrow at the start of a row shows the order's lines. *Mark as
shipped* is only on orders that are still open.

**Fields that come and go.** Open an order and choose *Refunded*. A box for the reason appears.

**A long job.** In *Products*, tick a few, choose *Check selected products* and press *Run*. A
strip at the top says how far it is, also when you go to another page.

**Two people at once.**

1. Under *Users*, add someone. After the first save, tick *Staff status* and *Superuser
   status*, and save again.
2. Log in as them in a private window, or in another browser. Two tabs of one browser share a
   login.
3. Open the same order in both, and change a quantity in one. Within about ten seconds, the
   other says who is editing. This needs Django 5.1 or newer, [because of
   SQLite](live.md#sqlite).
4. Save there. Then change the same quantity in the other, and save that too. It asks before it
   replaces anything.

**Someone who may do less.** Give an account *Staff status* and a few permissions in place of
*Superuser status*, and see what they get.

**Pages with Turbo and Stimulus.** *Desk orders* has all the examples from
[that guide](turbo.md), such as a board with cards to drag.

## Where the code is

| File | What's in it |
| --- | --- |
| `example/shop/admin.py` | The `ModelAdmin` classes, with actions, filters, tabs and conditional fields |
| `example/shop/dashboard.py` | The figures and charts on the home page |
| `example/shop/work.py` | The long job |
| `example/config/settings.py` | The colour and the menu, in `BACKROOM` at the end |
| `example/config/urls.py` | Both admins, side by side |
| `example/desk/` | The examples with Turbo and Stimulus |

Change something and reload the page. Try another `ACCENT` first: it's one line.

These settings are for your own computer only. `DEBUG` is on, and the `SECRET_KEY` is in the
repository.

## Start again

The database is `example/db.sqlite3`, and uploaded pictures are in `example/media`. Stop the
server and delete both, then run `migrate`, `seed_shop` and `createsuperuser` once more.

To use PostgreSQL instead, install `psycopg[binary]` and set `PGDATABASE` before each command.
The other variables of PostgreSQL, such as `PGHOST` and `PGUSER`, work too:

```sh
createdb shop
export PGDATABASE=shop
python manage.py migrate
```

## The example with maps

In `example_gis`, the same wholesaler plans its deliveries: depots are points, routes are lines,
and delivery areas are shapes. It needs the system libraries of
[GeoDjango](inv:django:std:doc#ref/contrib/gis/install/index) and SpatiaLite. On Debian or
Ubuntu:

```sh
sudo apt install gdal-bin libsqlite3-mod-spatialite
```

Then, in the same folder and virtual environment as above:

```sh
python example_gis/manage.py migrate
python example_gis/manage.py seed_deliveries
python example_gis/manage.py createsuperuser
python example_gis/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If the shop is still running, give this one another
port by adding `8001` to the last line. It has a database of its own, so also accounts of its
own.

The maps are loaded from OpenStreetMap, so they need an internet connection. Its servers are
[meant for light use](maps.md#where-the-pictures-come-from).

## If it doesn't start

| What you see | Why |
| --- | --- |
| `No module named 'django'` or `'backroom'` | The virtual environment isn't active, or `pip install` was run outside of it |
| `Cannot use ImageField because Pillow is not installed` | Pillow is missing: `pip install Pillow` |
| `no such table` | `migrate` hasn't run |
| `The shop already has data` | `seed_shop` only fills an empty shop. [Start again](#start-again) to have it fresh |
| `That port is already in use` | Another server is running. Use another port: `python manage.py runserver 8001` |
| `Could not find the GDAL library`, or `mod_spatialite` in an error | The example with maps needs the system libraries above. The shop doesn't |
