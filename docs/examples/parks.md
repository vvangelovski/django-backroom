# A parks guide

Parks with their areas, trails and huts. It brings together a tree of places from
[django-treebeard](../guides/lists.md#trees), maps, photos in an order, and texts that are also
shown on a page outside the admin.

![Dragging an area into another park, and undoing it](../_static/screenshots/tree-moving.webp)

## Start it

It needs the system libraries of [the example with maps](maps.md#start-it), and two more packages.

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
pip install django-treebeard nh3
python examples/parks/manage.py migrate
python examples/parks/manage.py seed_parks
python examples/parks/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

Log in as one of these. The password is `example` for each:

| Name | Who that is | What to try |
| --- | --- | --- |
| `ranger` | Looks after one park | On a phone, close a trail in Eagle Valley and say why. Then look at a trail in another park |
| `editor` | Writes the guide | Drag an area into another park and undo it. Add an area and draw its border. Drop a folder of photos on it, set the point that matters in the first one, and choose *View on site* |
| `admin` | May do everything | |

![Photos dropped on a gallery, put in order, and one cut to a banner](../_static/screenshots/gallery-moving.webp)

![The border of an area on a map](../_static/screenshots/parks-map.webp)

The page outside the admin uses the first photo as a banner, and the text as it was formatted:

![The page of a park, with a wide photo at the top](../_static/screenshots/parks-page.webp)

## Where the code is

| In `guide/` | What it shows |
| --- | --- |
| `may_change()` in `admin.py` | A right that holds for a place and everything below it |
| `PlaceAdmin.has_move_permission()` | A ranger changes a park, but [doesn't move it](../guides/lists.md#trees) in the tree |
| `WithinFilter` in `admin.py` | A filter that also finds what's further down in the tree |
| `description_html` in `models.py` | [Rich text](../guides/forms.md#rich-text) that's cleaned before it's shown |
| `PhotoInline` in `admin.py` | [A gallery](../guides/pictures.md#a-gallery) for places, trails and huts, by way of a generic relation |
| `park.html` | The first photo as a banner, cut around [the point that matters](../guides/pictures.md#the-point-that-matters-most) |
| `rangers_above()` in `admin.py` | Who else may change a place, because of what's above it |
| `check_nearby()` in `models.py` | A line drawn far from its park is refused |

## Start again

Stop the server, delete `examples/parks/db.sqlite3` and `examples/parks/media`, and run the
commands once more.

The accounts and settings are for your own computer only.
