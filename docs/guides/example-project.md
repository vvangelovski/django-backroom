# Run the example project

The repository has a small wholesaler's shop with products, customers and orders. It's the
quickest way to see Backroom, and nearly all pictures in this documentation come from it. There
are more, each for something else. All of them are in the folder `examples`:

| Example | Look here for |
| --- | --- |
| [Help desk](#the-help-desk) | Several clients in one admin, each seeing only their own tickets |
| [Holiday rentals](#holiday-rentals) | Every kind of form field, bookings, and work on a phone |
| [Online courses](#online-courses) | Content in several levels, put in order by dragging, with a review before it's public |
| [A cold chain](#a-cold-chain) | Live charts, alarms, trucks on a map, signed reports, and millions of rows |
| [A parks guide](#a-parks-guide) | A tree, maps, photos and formatted text |
| [Deliveries](#the-example-with-maps) | Only maps |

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
`examples/shop/shop/admin.py`.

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
| `examples/shop/shop/admin.py` | The `ModelAdmin` classes, with actions, filters, tabs and conditional fields |
| `examples/shop/shop/dashboard.py` | The figures and charts on the home page |
| `examples/shop/shop/work.py` | The long job |
| `examples/shop/config/settings.py` | The colour and the menu, in `BACKROOM` at the end |
| `examples/shop/config/urls.py` | Both admins, side by side |
| `examples/shop/desk/` | The examples with Turbo and Stimulus |

Change something and reload the page. Try another `ACCENT` first: it's one line.

These settings are for your own computer only. `DEBUG` is on, and the `SECRET_KEY` is in the
repository.

## Start again

The database is `examples/shop/db.sqlite3`, and uploaded pictures are in `examples/shop/media`. Stop the
server and delete both, then run `migrate`, `seed_shop` and `createsuperuser` once more.

To use PostgreSQL instead, install `psycopg[binary]` and set `PGDATABASE` before each command.
The other variables of PostgreSQL, such as `PGHOST` and `PGUSER`, work too:

```sh
createdb shop
export PGDATABASE=shop
python manage.py migrate
```

(the-help-desk)=
## The help desk

In `examples/helpdesk`, an agency answers the questions of the companies it works for. Its own
people and its clients use the same admin, and see different things in it. If your admin has
several companies, branches or teams in one database, start here.

![An agent's list of tickets. One is open, and shows its replies and an internal note](../_static/screenshots/helpdesk.webp)

In the same folder and virtual environment as above:

```sh
python examples/helpdesk/manage.py migrate
python examples/helpdesk/manage.py seed_helpdesk
python examples/helpdesk/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If the shop is still running, add another port, such as
`8001`, to the last line. The second command made these accounts. The password is `helpdesk` for
each:

| Name | Who that is | What they see |
| --- | --- | --- |
| `admin` | Runs the agency | Everything, and open tickets by client on the home page |
| `ana`, `ben` | Agents | The tickets of the clients they look after |
| `lena`, `piet`, `omar`, `greta` | Work for clients | Their own company's tickets, without internal notes |

### Try it as two people

Log in as `ana`, and as `lena` in a private window.

- **A client replies.** Open *Tickets* as Ana. As Lena, open "Wrong VAT on the invoice" and write
  a reply. Within about ten seconds, the ticket in Ana's list goes from *Answered* to *In
  progress*.
- **An internal note.** As Ana, tick *Hidden from client* on a reply. Lena doesn't find it in the
  ticket, its history or a search, and isn't told that something changed.
- **Two people in one ticket.** Open the same ticket in both windows. Each says who else has it
  open. For this, use Django 5.1 or newer.
- **Hand out several tickets.** As `admin`, tick a few and choose *Assign to Ben Adeyemi*. Those of
  a client that Ben doesn't look after stay as they were, and a message names them.
- **Look for a gap.** As Lena, change the number in the address of a ticket.

### How clients are kept apart

Each model has a `visible_to(user)` in `models.py`, and `get_queryset()` in `admin.py` asks it.
Lists, forms, look-ups, the search box, exports and [live updates](live.md) all start from
`get_queryset()`, so that covers most of it. It's the same in Django's admin.

These have to be thought of separately. In `admin.py`, look for "Clients:":

| What | How it could tell too much |
| --- | --- |
| The choices of a form | The page offers only their own projects, but a browser can send another's number. `formfield_for_foreignkey()` has to refuse it |
| A project that changes hands | Its new client could read the old one's tickets. `ProjectAdmin` keeps the client once there are any |
| An ordinary filter for a relation | It lists the projects of every client. `AutocompleteFilter` and Django's `RelatedOnlyFieldListFilter` don't |
| `search_fields` | Searching replies would find a ticket by a word in an internal note |
| A computed column | The date of the last reply must not count internal notes |
| The history | Django writes down each added row, also an internal note |
| Uploaded files | With `MEDIA_URL`, whoever has the address can open them. Here a view checks first |
| The [home page](home-page.md) | Its function makes its own queries |
| Moving a ticket to another client's project | They could read everything said so far, so the project can't be changed |

`tests_helpdesk/test_access.py` logs in as one client and tries all of these. You can use it as a
start for your own.

Someone who has a ticket open is named to others who may open it, so clients see an agent's name
there. If yours shouldn't, set [`live = False`](live.md#turning-it-off) on that `ModelAdmin`.

To start again, stop the server, delete `examples/helpdesk/db.sqlite3` and `examples/helpdesk/uploads`,
and run the commands once more. The accounts are for your own computer only.

## Holiday rentals

`examples/rentals` is for a look at form fields: a home has nearly every kind there is, from a
colour and a duration to JSON. It also has bookings that can't overlap, and a page for someone who
works on a phone.

```sh
python examples/rentals/manage.py migrate
python examples/rentals/manage.py seed_rentals
python examples/rentals/manage.py runserver
```

| Name | Who that is | What to try |
| --- | --- | --- |
| `bookings` | Takes bookings | Book a home that's taken. Make a stay longer, and see its price change |
| `homes` | Looks after the homes | Open a home and go through its tabs. Give it two seasons that overlap |
| `cleaner` | Cleans them | On a phone, find the door code, mark today's work as done, and report a dripping tap |
| `admin` | May do everything | |

The password is `example` for each, here and in the next three examples.

| In `homes/admin.py` | What it shows |
| --- | --- |
| `BookingAdmin.save_model()` | A price that's worked out, unless someone typed one |
| `SeasonFormSet` | A rule about all rows of an inline |
| `StayInline` | What belongs to a guest, only to look at, with a link to each |
| `CleaningAdmin` | People who see only their own work, and may change only part of it |

The column with the pictures in the list of homes is `HomeAdmin.photo()`, a method like any other.

## Online courses

Django has no inlines inside inlines. `examples/courses` shows a way around it for content in four
levels: a course has sections, those have lessons, and a quiz has questions with answers. Each
level is an inline of the one above it, with a link to a page of its own, and each page links back
up. One tab of a course shows everything in it.

```sh
python examples/courses/manage.py migrate
python examples/courses/manage.py seed_courses
python examples/courses/manage.py runserver
```

| Name | Who that is | What to try |
| --- | --- | --- |
| `teacher` | Writes two of the courses | Drag the lessons of "Sourdough" into another order. Send it for review |
| `editor` | Reviews and publishes | Send a course back with a remark, or publish it. Copy one with everything in it |
| `colleague`, `admin` | Another teacher, and someone who may do everything | |

A teacher can change a course only while it's a draft. Otherwise something could reach students
that nobody has reviewed. `OwnCoursesMixin` in `school/admin.py` has that rule for all levels.
Nobody publishes their own course, and `reopen()` shows [a button that asks for
more](actions.md#what-happens-next) than a yes or no.

## A parks guide

`examples/parks` brings together a tree of places from
[django-treebeard](lists.md#trees), maps, photos in an order, and texts
that are also shown on a page outside the admin. It needs the system libraries of
[the example with maps](#the-example-with-maps), and two more packages:

```sh
pip install django-treebeard nh3
python examples/parks/manage.py migrate
python examples/parks/manage.py seed_parks
python examples/parks/manage.py runserver
```

| Name | Who that is | What to try |
| --- | --- | --- |
| `ranger` | Looks after one park | On a phone, close a trail in Eagle Valley and say why. Then look at a trail in another park |
| `editor` | Writes the guide | Drag an area into another park and undo it. Add an area and draw its border. Drop a folder of photos on it, set the point that matters in the first one, and choose *View on site* |
| `admin` | May do everything | |

| In `guide/` | What it shows |
| --- | --- |
| `may_change()` in `admin.py` | A right that holds for a place and everything below it |
| `WithinFilter` in `admin.py` | A filter that also finds what's further down in the tree |
| `description_html` in `models.py` | [Rich text](forms.md#rich-text) that's cleaned before it's shown |
| `PhotoInline` in `admin.py` | [A gallery](pictures.md#a-gallery) for places, trails and huts, by way of a generic relation |
| `park.html` | The first photo as a banner, cut around [the point that matters](pictures.md#the-point-that-matters-most) |
| `rangers_above()` in `admin.py` | Who else may change a place, because of what's above it |
| `check_nearby()` in `models.py` | A line drawn far from its park is refused |

## A cold chain

`examples/coldchain` is the largest one. A company stores and drives vaccines and food, and has to
prove that nothing got too warm. It's for a look at what Backroom does with things that change all
the time: a control room that follows some twenty sensors, alarms that somebody has to take,
trucks on a map, and a long list of readings.

```sh
pip install django-treebeard
python examples/coldchain/manage.py migrate
python examples/coldchain/manage.py seed_coldchain
python examples/coldchain/manage.py runserver
```

Then bring it to life in a second window. Temperatures drift, doors stay open, cooling breaks down
now and then, and the trucks drive:

```sh
python examples/coldchain/manage.py simulate
python examples/coldchain/manage.py simulate --trouble "Cold room 1"  # Or with trouble right away
```

| Name | Who that is | What to try |
| --- | --- | --- |
| `operator` | Watches the control room | Leave the home page open while the simulator runs. Open *Places* and see which site has an alarm. Send a truck somewhere |
| `technician`, `colleague` | Repair what's broken | On a phone, take an alarm, add a photo, and hand it over or close it |
| `quality` | Answers for the goods | Tick a few goods and choose *Write reports*. Sign one, then try to change it. *Correct* writes one that takes its place |
| `customer`, `seafood` | Own some of the goods | Look for anything of the other's |
| `nightshift`, `admin` | Another operator, and someone who may do everything | |

An alarm that nobody takes goes to the next person on call after ten minutes. Who that would be is
printed where the server or the simulator runs.

| In `chain/` | What it shows |
| --- | --- |
| `Board` in `charts.py` | [A part of the home page of its own](home-page.md#your-own), with a small line for each room |
| `Place` in `models.py` | [A tree](lists.md#trees) of sites, buildings, rooms and trucks. `PlaceManager.move()` refuses to put a room into a truck, also when it's dragged |
| `PlaceAdmin.get_queryset()` in `admin/places.py` | A column that counts what's further down in the tree |
| `AlarmAdmin` in `admin/alarms.py` | An object that's changed with [buttons](actions.md) only. Two of them [ask for more](actions.md#what-happens-next) first |
| `live_chart()` in `admin/common.py`, `again` in `chain.js` | A piece of a form that's loaded again every few seconds |
| `TruckAdmin.map_view()` in `admin/places.py` | A map on [a page of its own](templates-and-scripts.md#pages-of-your-own), without GeoDjango. Its markers follow the table below it |
| `ReadingPaginator` in `admin/sensors.py` | A list of millions that isn't counted each time |
| `exports.py`, `draft_many()` in `reports.py` | Work that [shows how far it is](progress.md), and a file that only the person who asked can download |
| `Report` in `models.py` | A signed report can't be changed or deleted, and shows if somebody did it in the database |

To see it with two million readings, start with `seed_coldchain --days 300`. That takes about a
minute. On our machine, pages of the list then opened in less than a third of a second. Only filtering by
temperature, which has no index, took one or two.

(the-example-with-maps)=
## The example with maps

In `examples/maps`, the same wholesaler plans its deliveries: depots are points, routes are lines,
and delivery areas are shapes. It needs the system libraries of
[GeoDjango](inv:django:std:doc#ref/contrib/gis/install/index) and SpatiaLite. On Debian or
Ubuntu:

```sh
sudo apt install gdal-bin libsqlite3-mod-spatialite
```

Then, in the same folder and virtual environment as above:

```sh
python examples/maps/manage.py migrate
python examples/maps/manage.py seed_deliveries
python examples/maps/manage.py createsuperuser
python examples/maps/manage.py runserver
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
