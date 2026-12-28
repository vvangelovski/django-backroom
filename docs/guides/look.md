# Look

An admin that looks like the rest of your product is one people take seriously, and find
their way in. With Django's admin that takes a stylesheet and templates of your own, which
you check again at every upgrade. Here, two settings go a long way:

```python
BACKROOM = {
    "ACCENT": "#7a2e3b",
    "LOGO": "shop/logo.svg",
}
```

`ACCENT` is your brand colour. Backgrounds, lines and links are derived from it, for the
light and the dark theme. A colour that's too pale or too dark to read is adjusted for
links, and used as it is where it's a background.

`LOGO` is a static file, or a full address. Without one, the sidebar shows
{attr}`~django.contrib.admin.AdminSite.site_header`. With one, that text is what screen readers
say for the picture. To show both, use a picture with
the name in it.

![The home page in the dark theme](../_static/screenshots/home-dark.webp)

The theme follows the system. Everyone can choose light or dark in the sidebar.

## A coloured sidebar

```python
BACKROOM = {
    "ACCENT": "#7a2e3b",
    "SIDEBAR_COLOR": "accent",
}
```

![A list of orders beside a sidebar in dark red](../_static/screenshots/sidebar-color.webp)

The sidebar gets a deep shade of your brand colour, and a quieter one in the dark theme. What's inside
is derived from it: the text, the lines, the search button and the page you're on. For
another colour than the brand's, write it as `#rrggbb`. A colour that's too light for white text is
darkened until it can be read.

Use a [`LOGO`](#look) that can be seen on a dark background, because it's one in both themes.

## Anything else

For another typeface, a denser list or one field that has to stand out, add a stylesheet.
[Your own styles](styling.md) has examples to copy, and every variable and class.

## Sidebar

Without `SIDEBAR`, the menu lists every model by app. With it, you decide:

```python
BACKROOM = {
    "SIDEBAR": [
        {
            "title": "Selling",
            "items": [
                "shop.Order",
                "shop.Customer",
                {
                    "label": "Prices",
                    "url": "/prices/",
                    "permission": "shop.view_product",
                },
            ],
        },
        {"title": "Access", "items": ["auth.User", "auth.Group"]},
    ],
}
```

The list replaces the whole menu. Models you leave out are still on the home page and in
the search box. Models someone may not see are left out by themselves. If an entry leads to a page
below another entry's address, only the closest one is marked as the current page.

`permission` on a link is the name of a permission, or a function to ask:
`"shop.access:sees_prices"` calls `sees_prices(request)` in `shop/access.py`. It only
hides the link. The page behind it needs a check of its own.

For another menu for each role, or none, see [](apps.md#a-smaller-menu-or-none).

### A narrow sidebar

The button beside the site's name folds the sidebar to a strip of icons, and opens it again. The name of
an entry shows when the mouse is on it, or when it has the keyboard's focus. The strip leaves out
the box *Find a page*, the account, the theme and the name of the environment.

In a window less than 1024 pixels wide it starts as a strip. Once someone presses the button, their
browser remembers that choice for every window. On a phone, there's the *Menu* button instead.

If you fill the `sidebar` block without `{{ block.super }}`, there's no such button, and your sidebar stays wide.

## Icons

Every model has an icon in the sidebar and on the home page. Backroom guesses it from the name of
the model: a `Customer` gets a person, and a `Shipment` a truck. If the guess is wrong, choose
another on the `ModelAdmin`:

```python
class ShipperAdmin(admin.ModelAdmin):
    icon = "ship"
```

or in the settings, for models of other packages or for a whole app:

```python
BACKROOM = {
    "ICONS": {
        "auth.Group": "key-round",
        "billing": "banknote",
    },
}
```

If there are several, the setting for the model wins, then `icon` on the class, then the setting
for the app.

These are the names to choose from:

`banknote`, `bed`, `bell`, `book`, `box`, `boxes`, `briefcase`, `bug`, `building-2`,
`calendar`, `calendar-clock`, `camera`, `car`, `chart-column`, `circle-alert`,
`circle-check`, `circle-help`, `clipboard-list`, `clock`, `copy`, `cpu`, `credit-card`,
`database`, `download`, `dumbbell`, `external-link`, `eye`, `factory`, `file-text`,
`flag`, `folder`, `gift`, `globe`, `graduation-cap`, `handshake`, `hash`, `heart`,
`history`, `house`, `image`, `info`, `key-round`, `landmark`, `languages`, `layers`,
`library`, `link`, `list`, `lock`, `mail`, `map`, `map-pin`, `megaphone`, `menu`,
`message-square`, `music`, `newspaper`, `notebook-pen`, `package`, `palette`,
`paw-print`, `pencil`, `percent`, `phone`, `pill`, `plane`, `plug`, `plus`, `puzzle`,
`receipt`, `receipt-text`, `recycle`, `rss`, `school`, `search`, `server`, `settings`,
`shapes`, `ship`, `shopping-cart`, `sprout`, `star`, `stethoscope`, `store`, `sun`,
`table-2`, `tag`, `tags`, `ticket`, `trash-2`, `triangle-alert`, `trophy`, `truck`,
`upload`, `user`, `users`, `users-round`, `utensils`, `video`, `wallet`, `warehouse`,
`wrench`, `zap`.

They're from [Lucide](https://lucide.dev/icons/), which has many more. To use one, copy its
SVG and paste what's between `<svg>` and `</svg>`:

```python
"ICONS": {"shop.Anchor": '<path d="M12 6v16"/><circle cx="12" cy="4" r="2"/>'}
```

Other sets work if they're drawn as lines in a box of 24 by 24. The icons are part of the
page, so there's no font or file to load. They're for the eye only: screen readers get the
text next to them.
