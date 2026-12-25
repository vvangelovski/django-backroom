# The help desk

In `examples/helpdesk`, an agency answers the questions of the companies it works for. Its own
people and its clients use the same admin, and see different things in it. If your admin has
several companies, branches or teams in one database, start here.

![An agent's list of tickets. One is open, and shows its replies and an internal note](../_static/screenshots/helpdesk.webp)

## Start it

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
python examples/helpdesk/manage.py migrate
python examples/helpdesk/manage.py seed_helpdesk
python examples/helpdesk/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

The second command made these accounts. The password is `helpdesk` for each:

| Name | Who that is | What they see |
| --- | --- | --- |
| `admin` | Runs the agency | Everything, and open tickets by client on the home page |
| `ana`, `ben` | Agents | The tickets of the clients they look after |
| `lena`, `piet`, `omar`, `greta` | Work for clients | Their own company's tickets, without internal notes |

## Try it as two people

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

## How clients are kept apart

Each model has a `visible_to(user)` in `models.py`, and `get_queryset()` in `admin.py` asks it.
Lists, forms, look-ups, the search box, exports and [live updates](../guides/live.md) all start from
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
| The [home page](../guides/home-page.md) | Its function makes its own queries |
| Moving a ticket to another client's project | They could read everything said so far, so the project can't be changed |

`tests_helpdesk/test_access.py` logs in as one client and tries all of these. You can use it as a
start for your own.

Someone who has a ticket open is named to others who may open it, so clients see an agent's name
there. If yours shouldn't, set [`live = False`](../guides/live.md#turning-it-off) on that
`ModelAdmin`.

## Start again

Stop the server, delete `examples/helpdesk/db.sqlite3` and
`examples/helpdesk/uploads`, and run the commands once more.

The accounts and settings are for your own computer only.
