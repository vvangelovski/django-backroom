# Maps

A delivery area is easier to check on a map than as a list of coordinates.

![A delivery area on a map. Each corner has a handle, with a smaller dot between them](../_static/screenshots/map.webp)

Django's admin has a map too. This is what's better about ours:

- **People who may only look see a map.** Django shows them the coordinates as text.
- **Corners are visible.** Each has a handle to drag, and works with the keyboard as well.
- **A point has boxes** for latitude and longitude, to type or paste into.
- **It fits a phone,** and one stray click doesn't move a point.
- **The scripts come with the package.** Django's load from a public server.

If your project uses [GeoDjango](inv:django:std:doc#ref/contrib/gis/index), geometry
fields get a map from Backroom, on a plain `ModelAdmin` as well as a
{class}`~django.contrib.gis.admin.GISModelAdmin`. There's nothing to turn on.

People can draw, move and remove points, lines and areas. A field for one point also has
boxes for latitude and longitude, where a pair such as `53.54, 9.98` can be pasted into the
first. Under *As text*, every field takes such a pair, GeoJSON or WKT. That can be the whole
content of a GeoJSON file. Heights in it are left out. Read-only fields show a map too.

| To | With the mouse or a finger | With the keyboard |
| --- | --- | --- |
| Choose a shape | Click it | Tab to it, then Enter |
| Move a corner | Drag its handle | Tab to it, then the arrow keys |
| Add a corner | Drag the smaller dot between two corners | Under *As text* |
| Remove a corner | Under *As text* | Tab to it, then Delete |
| Go on with a line from its end | **Continue the line** | **Continue the line** |
| Take back the last step | **Undo** | **Undo**, or Ctrl Z in the map |
| Remove the whole shape | **Remove** | **Remove** |

A click places a single point. After that, only dragging, the arrow keys or the boxes move it, so
a stray click changes nothing.

A field for several shapes, such as a
{class}`~django.contrib.gis.db.models.MultiPolygonField`, also accepts a single one. A
shape that was started but not finished isn't dropped: the form asks to finish or
cancel it before saving.

Shapes stored in another coordinate system are converted for the map, and back when
they're saved. A shape that nobody changed is kept exactly as it was. Django's own map converts it at every
save, which moves it by a fraction of a millimetre each time.

```python
BACKROOM = {
    "MAP": {
        "tiles": "https://tiles.example.com/{z}/{x}/{y}.png",
        "attribution": "&copy; Example Maps",
        "center": [53.54, 9.98],  # Latitude, longitude.
        "zoom": 11,
        "max_zoom": 19,
    }
}
```

`center` and `zoom` are where an empty map starts. Coordinates in `gis_widget_kwargs` on
a `GISModelAdmin` win for its own fields.

## Check what was drawn

A shape with too few corners is refused. An area whose border crosses itself isn't, because
some projects have to store those. It can't be measured or searched, though, so refuse it if
yours has no use for it:

```python
def check_outline(shape):
    if not shape.valid:
        raise ValidationError("The outline crosses itself.")


class DeliveryArea(models.Model):
    area = models.MultiPolygonField(validators=[check_outline])
```

Two numbers the wrong way round are a place as well, only a very different one. `check_nearby()`
in `examples/maps/deliveries/models.py` refuses what's far from the depot it belongs to.

## Where the pictures come from

Without `tiles`, they come from OpenStreetMap's own servers. Those are
[meant for light use](https://operations.osmfoundation.org/policies/tiles/), so choose a
provider before many people work with it, and give their credit in `attribution`.

The tile server learns the address of your site, but not which page was open. If you use
a [content security policy](deploying.md#content-security-policy), allow the server in
`img-src`.

## Limits

- A new hole in an area has to be added as text. The corners of existing holes can be
  moved.
- A shape with more than 1,000 corners only has handles for the corners in view. Zoom in to
  move them.
- The [history](forms.md#history) says that a shape changed, not from what to what.
- Fields with a third dimension stay text boxes, as in Django.
- Rasters aren't supported.
- A widget class you wrote yourself is kept.

## With django-leaflet

Forms that use `LeafletGeoAdmin` of [django-leaflet](https://django-leaflet.readthedocs.io/) keep its map. Its
buttons lie over the ones to save, and older versions make the page wider than the window. Two lines in
[a stylesheet of yours](styling.md) put that right:

```css
.br-field .leaflet-container {
  width: 100%;
  isolation: isolate;
}
```

Or take its class off, and the form gets the map on this page.

## Try it

The repository has two examples: [deliveries](../examples/maps.md), with depots, routes and delivery
areas, and [a parks guide](../examples/parks.md), with trails, huts and borders.
