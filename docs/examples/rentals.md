# Holiday rentals

A letting agency with homes, guests, bookings and cleaners. It's for a look at form fields: a home
has nearly every kind there is, from a colour and a duration to JSON. It also has bookings that
can't overlap, and a page for someone who works on a phone.

![The list of homes, with a picture, the price and the colour of each](../_static/screenshots/rentals.webp)

## Start it

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
python examples/rentals/manage.py migrate
python examples/rentals/manage.py seed_rentals
python examples/rentals/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

Log in as one of these. The password is `example` for each:

| Name | Who that is | What to try |
| --- | --- | --- |
| `bookings` | Takes bookings | Book a home that's taken. Make a stay longer, and see its price change |
| `homes` | Looks after the homes | Open a home and go through its tabs. Give it two seasons that overlap |
| `cleaner` | Cleans them | On a phone, find the door code, mark today's work as done, and report a dripping tap |
| `admin` | May do everything | |

![The form of a home, with its tabs and its seasons](../_static/screenshots/rentals-form.webp)

The cleaner's home page has today's work, and the form of a cleaning lets them change only what's
theirs:

![A cleaner's home page on a phone, with today's work](../_static/screenshots/rentals-phone.webp){width=300px}
![The form for one cleaning, with the door code and a box for what's broken](../_static/screenshots/rentals-phone-form.webp){width=300px}

## Where the code is

| In `homes/admin.py` | What it shows |
| --- | --- |
| `BookingAdmin.save_model()` | A price that's worked out, unless someone typed one |
| `SeasonFormSet` | A rule about all rows of an inline |
| `StayInline` | What belongs to a guest, only to look at, with a link to each |
| `CleaningAdmin` | People who see only their own work, and may change only part of it |
| `HomeAdmin.photo()` | [A picture in a list](../guides/lists.md#a-picture-in-a-row) |
| `CleaningAdmin.get_actions()` | A bulk action for each person who cleans |

## Start again

Stop the server, delete `examples/rentals/db.sqlite3` and `examples/rentals/media`, and run the
commands once more.

The accounts and settings are for your own computer only. On a real site, contracts would need more
than this. Here they're under `MEDIA_URL`, like the pictures, so whoever has the address can open
them. [The help desk](helpdesk.md#how-clients-are-kept-apart) shows how to check who's asking.
