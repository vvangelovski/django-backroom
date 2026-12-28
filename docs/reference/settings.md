# Settings

All settings are keys of one dictionary, `BACKROOM`, and all are optional. A
[system check](checks.md) reports names it doesn't know.

```python
BACKROOM = {
    "ACCENT": "#7a2e3b",
    "HOME": "shop.dashboard.home",
}
```

## `ACCENT`

Default: `"#0b6157"`

Your brand colour, written as `#rrggbb`. See [](../guides/look.md).

## `SIDEBAR_COLOR`

Default: `None`, for a light grey, or a dark one in the dark theme

`"accent"` for a sidebar in a deep shade of `ACCENT`, or another colour written as `#rrggbb`. See
[](../guides/look.md#a-coloured-sidebar).

## `LOGO`

Default: `None`

The path of a static file, or a full address. Without it, the site's header text is
shown.

## `STYLES`

Default: `[]`

Static files with styles of your own, loaded after ours. See
[](../guides/styling.md).

## `SIDEBAR`

Default: `None`, for every model by app

A list of sections. Each has a `title` and `items`. An item is a model written as
`"app_label.ModelName"`, or a dictionary with:

`label`, `url`
: What it says and where it leads. Both are needed. The label, like a section's `title`,
  can be a `gettext_lazy` string.

`icon`
: An icon, as in [`ICONS`](#icons). Optional.

`permission`
: A permission such as `"shop.view_product"`, or a function that takes the request,
  written as `"path.to.module:function"`. Optional.

Instead of the list, `SIDEBAR` can be the path of a function that takes the request and returns
one, such as `"shop.menu.sidebar"`. That's for apps that add to the menu when Django starts, or
for a menu that differs by user. `None` from it means every model by app, and `False` no menu at all.

See [](../guides/look.md#sidebar).

## `SIDEBAR_TOOLS`

Default: `("search", "find", "theme")`

What the sidebar has besides the links: the button for [Ctrl K](../guides/search.md), the box *Find a page*, and the
choice of light or dark. Or the path of a function that takes the request and returns a list of them. See
[](../guides/apps.md#a-smaller-menu-or-none).

## `ICONS`

Default: `{}`, for a guess from the name of each model

Icons for the sidebar and the home page, by `"app_label.ModelName"` or by `"app_label"`
for all models of an app. See [](../guides/look.md#icons).

## `HOME`

Default: `None`

The path of a function that takes the request and returns a list of parts, or a
response. See [](../guides/home-page.md).

## `ENVIRONMENT`

Default: `None`

What to call this copy of the site, such as `"Staging"`. It's then
[on every page](../guides/deploying.md#telling-staging-from-production). It's yellow. For another
colour, add one of the [label colours](../guides/lists.md#coloured-labels):
`("Production", "danger")`.

## `HOME_REFRESH`

Default: `30`

How often, in seconds, an open home page checks whether what `HOME` returns
[has changed](../guides/home-page.md#figures-that-update-themselves). `None` turns it off.

## `HISTORY_VALUES`

Default: `False`

Whether the history keeps [old and new values](../guides/forms.md#history). Without it, it only
says which fields changed, as Django's does, and values that were stored before aren't shown.
Before you turn it on, see which [secrets](../guides/access.md#secrets) and which
[personal data](../guides/access.md#personal-data-in-the-history) it would copy.

## `SEARCH`

Default: `None`, for every model with `search_fields`, except those that turn out to be slow

The models the search box covers, as `"app_label.ModelName"`. See
[](../guides/search.md).

## `MAP`

Default: `{}`

A dictionary for GeoDjango's fields. See [](../guides/maps.md).

`tiles`
: The address of a tile server, with `{z}`, `{x}` and `{y}`. OpenStreetMap by default.

`attribution`
: Its credit, as HTML.

`center`
: Where an empty map starts, as `[latitude, longitude]`. Default: `[20, 0]`.

`zoom`
: How close it starts. Default: `2`, about the whole world.

`max_zoom`
: The closest there is. Default: `19`.

## `LIVE`

Default: `"poll"`

Whether open pages keep up with what others do: who else has a form open, changed rows in
lists, figures on the home page. [What people see](../guides/live.md)

`"poll"`
: They ask the server every ten seconds.

`"stream"`
: They also hear about changes at once. Needs PostgreSQL or Redis, and
  [a second process](../guides/instant-updates.md).

`False`
: Off. Pages show how things were when they were opened.

## `LIVE_IDLE`

Default: `900`

After how many seconds without a key or the mouse an open page stops keeping up. It goes on when someone is back.
`None` means never, for a screen that nobody touches. Each open page then asks day and night.

## `LIVE_DATABASE`

Default: `"default"`

For `"stream"`: the name in {setting}`DATABASES` to listen on. It has to lead to the same
database as `"default"`, and not through a connection pooler. Not used with `LIVE_REDIS`.

## `LIVE_REDIS`

Default: `None`

For `"stream"`: the address of a Redis server, such as `"redis://localhost:6379"`. It then
[carries the news](../guides/instant-updates.md#postgresql-or-redis) instead of PostgreSQL,
which works with any database. Needs the package `redis`.
