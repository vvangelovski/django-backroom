# Example projects

Seven complete projects are in the repository, in the folder `examples`. Each has a command that
fills it with made-up data, and with drawn pictures where it has any, so there's something to see
from the start. They're also there to copy from: each page says where to find what in the code.

| Example | Look here for |
| --- | --- |
| [The shop](shop.md) | A first look, and the same `admin.py` in Django's admin beside it |
| [Help desk](helpdesk.md) | Several clients in one admin, each seeing only their own tickets |
| [Holiday rentals](rentals.md) | Every kind of form field, bookings, and work on a phone |
| [Online courses](courses.md) | Content in several levels, put in order by dragging, with a review before it's public |
| [A parks guide](parks.md) | A tree, maps, photos and formatted text |
| [A cold chain](coldchain.md) | Live charts, alarms, trucks on a map, signed reports, and millions of rows |
| [Deliveries](maps.md) | Only maps |

If you don't know which, start with the shop. If you're about to build an admin of your own, look
at the help desk and the cold chain too: they have a role for each kind of person. With a coding
agent, [the skill](../guides/coding-agents.md#start-a-new-project) knows which part of which
example solves what.

(set-up-once)=
## Set up once

You need Git, and Python 3.12 or newer for the newest Django. An older Python gets an older
Django, which works too. The database is a file, so there's no server to set up.

```sh
git clone https://github.com/vvangelovski/django-backroom.git
cd django-backroom
python -m venv .venv
source .venv/bin/activate
pip install -e . Pillow
```

On Windows, the fourth line is `.venv\Scripts\activate`. Pillow is for the pictures.
If you use [uv](https://docs.astral.sh/uv/), `uv venv` and `uv pip install -e . Pillow` do the
same.

Then go on with the page of an example. Each has a database of its own, in a file in its folder.

## What the commands are called

| Example | Fills it | Accounts |
| --- | --- | --- |
| The shop | `python manage.py seed_shop` | `createsuperuser` makes yours |
| Help desk | `python examples/helpdesk/manage.py seed_helpdesk` | By role, password `helpdesk` |
| Holiday rentals | `python examples/rentals/manage.py seed_rentals` | By role, password `example` |
| Online courses | `python examples/courses/manage.py seed_courses` | By role, password `example` |
| A parks guide | `python examples/parks/manage.py seed_parks` | By role, password `example` |
| A cold chain | `python examples/coldchain/manage.py seed_coldchain` | By role, password `example` |
| Deliveries | `python examples/maps/manage.py seed_deliveries` | `createsuperuser` makes yours |

Run `migrate` before it, as on each page. Accounts with a known password are only made while
`DEBUG` is on.

## If it doesn't start

| What you see | Why |
| --- | --- |
| `No module named 'django'` or `'backroom'` | The virtual environment isn't active, or `pip install` was run outside of it |
| `Cannot use ImageField because Pillow is not installed` | Pillow is missing: `pip install Pillow` |
| `no such table` | `migrate` hasn't run |
| `The shop already has data` | `seed_shop` only fills an empty shop. [Start again](shop.md#start-again) to have it fresh |
| `That port is already in use` | Another server is running. Use another port: `python manage.py runserver 8001` |
| `Could not find the GDAL library`, or `mod_spatialite` in an error | [Deliveries](maps.md#start-it) and the parks guide need two system libraries. The others don't |
