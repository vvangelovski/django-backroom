# Deliveries on a map

The wholesaler of [the shop](shop.md) plans its deliveries: depots are points, routes are lines, and
delivery areas are shapes with several parts. It's ordinary GeoDjango admin code, and small.

![The form of a delivery area, with its shape on a map](../_static/screenshots/map.webp)

## Start it

It needs the system libraries of
[GeoDjango](inv:django:std:doc#ref/contrib/gis/install/index) and SpatiaLite. On Debian or Ubuntu:

```sh
sudo apt install gdal-bin libsqlite3-mod-spatialite
```

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
python examples/maps/manage.py migrate
python examples/maps/manage.py seed_deliveries
python examples/maps/manage.py createsuperuser
python examples/maps/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

Log in with the account you just made. It has a database of its own, so also accounts of its own.

The maps are loaded from OpenStreetMap, so they need an internet connection. Its servers are
[meant for light use](../guides/maps.md#where-the-pictures-come-from).

## What to try

**Draw.** Open a delivery area and drag a corner of its shape. *Undo* takes back one step.

**Type instead.** Each map has *As text*, for coordinates that you have from somewhere else.

**A mistake.** Swap the two numbers of a point. The form says that it's far from the depot.

**An order.** Open a route and drag its stops.

## Where the code is

| In `deliveries/` | What it shows |
| --- | --- |
| `admin.py` | `GISModelAdmin` as in any project. Only `ordering_field` is written for Backroom |
| `check_nearby()` in `models.py` | A place with latitude and longitude swapped is refused |
| `DeliveryArea` in `models.py` | A shape that's stored in another coordinate system |

## Start again

Stop the server, delete `examples/maps/db.sqlite3` and run the commands once more.

The accounts and settings are for your own computer only.
