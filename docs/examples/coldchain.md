# A cold chain

The largest example. A company stores and drives vaccines and food, and has to prove that nothing
got too warm. It's for a look at what Backroom does with things that change all the time: a control
room that follows some twenty sensors, alarms that somebody has to take, trucks on a map, and a
long list of readings.

![The control room. A cold room gets too warm, and its tile changes](../_static/screenshots/coldchain-moving.webp)

## Start it

It needs one more package, `django-treebeard`.

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
pip install django-treebeard
python examples/coldchain/manage.py migrate
python examples/coldchain/manage.py seed_coldchain
python examples/coldchain/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

Then bring it to life in a second window. Temperatures drift, doors stay open, cooling breaks down
now and then, and the trucks drive:

```sh
python examples/coldchain/manage.py simulate
```

Add `--trouble "Cold room 1"` to have that one break down right away.

Log in as one of these. The password is `example` for each:

| Name | Who that is | What to try |
| --- | --- | --- |
| `operator` | Watches the control room | Leave the home page open while the simulator runs. Open *Places* and see which site has an alarm. Send a truck somewhere |
| `technician`, `colleague` | Repair what's broken | On a phone, take an alarm, add a photo, and hand it over or close it |
| `quality` | Answers for the goods | Tick a few goods and choose *Write reports*. Sign one, then try to change it. *Correct* writes one that takes its place |
| `customer`, `seafood` | Own some of the goods | Look for anything of the other's |
| `nightshift`, `admin` | Another operator, and someone who may do everything | |

An alarm that nobody takes goes to the next person on call after ten minutes. Who that would be is
printed where the server or the simulator runs.

![On a phone, a technician takes an alarm and looks at the live chart](../_static/screenshots/coldchain-alarm-moving.webp){width=300px}

![Trucks moving on a map, with a table below it](../_static/screenshots/coldchain-map-moving.webp)

![A signed report, with a chart and its verdict](../_static/screenshots/coldchain-report.webp)

## Where the code is

| In `chain/` | What it shows |
| --- | --- |
| `Board` in `charts.py` | [A part of the home page of its own](../guides/home-page.md#your-own), with a small line for each room |
| `Place` in `models.py` | [A tree](../guides/lists.md#trees) of sites, buildings, rooms and trucks. `PlaceManager.move()` refuses to put a room into a truck, also when it's dragged |
| `PlaceAdmin.get_queryset()` in `admin/places.py` | A column that counts what's further down in the tree |
| `AlarmAdmin` in `admin/alarms.py` | An object that's changed with [buttons](../guides/actions.md) only. Two of them [ask for more](../guides/actions.md#what-happens-next) first |
| `live_chart()` in `admin/common.py`, `again` in `chain.js` | A piece of a form that's loaded again every few seconds |
| `TruckAdmin.map_view()` in `admin/places.py` | A map on [a page of its own](../guides/templates-and-scripts.md#pages-of-your-own), without GeoDjango. Its markers follow the table below it |
| `ReadingPaginator` in `admin/sensors.py` | A list of millions that isn't counted each time |
| `exports.py`, `draft_many()` in `reports.py` | Work that [shows how far it is](../guides/progress.md), and a file that only the person who asked can download |
| `as_text()` in `exports.py` | A name that starts with `=` doesn't become a formula in a spreadsheet |
| `visible_to()` in `models.py` | A customer sees their own goods. Someone whose company was forgotten sees none, not all |
| `Report` in `models.py` | A signed report can't be changed or deleted, and shows if somebody did it in the database |

## With millions of rows

To see it with two million readings, start with `seed_coldchain --days 300`. That takes about a
minute. On our machine, pages of the list then opened in less than a third of a second. Only
filtering by temperature, which has no index, took one or two.

## Start again

Stop the server, delete `examples/coldchain/db.sqlite3` and `examples/coldchain/uploads`, and run
the commands once more.

The accounts and settings are for your own computer only.
