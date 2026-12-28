"""
Optional settings, all under one name::

    BACKROOM = {
        "ACCENT": "#0b6157",
        "LOGO": "shop/logo.svg",
        "STYLES": ["shop/admin.css"],
        "SIDEBAR": [
            {
                "title": "Catalogue",
                "items": [
                    "shop.Product",
                    {"label": "Price list", "url": "/prices/"},
                ],
            },
        ],
    }
"""

import re

from django.conf import settings
from django.templatetags.static import static
from django.utils.module_loading import import_string

from . import icons

TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
ATTRIBUTION = (
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> '
    "contributors"
)

# What a label can say about a value. The colours are in the stylesheet.
LABELS = ("neutral", "info", "success", "warning", "danger")

# What ``page_labels`` can rename or leave out.
PAGE_LABELS = (
    "add",
    "change",
    "view",
    "list",
    "history",
    "save",
    "save_and_continue",
    "save_and_add_another",
    "delete",
)

DEFAULTS = {
    # Brand colour, as #rrggbb. The whole palette is derived from it.
    "ACCENT": "#0b6157",
    # "accent" for a sidebar in a deep shade of ACCENT, or another colour as #rrggbb.
    # Without one, it's a light grey, or a dark one in the dark theme.
    "SIDEBAR_COLOR": None,
    # Static file path or URL. The site header text is used without one.
    "LOGO": None,
    # Which copy of the site this is, such as "Staging", shown at the top of each page.
    # ("Production", "danger") also picks one of the colours for labels.
    "ENVIRONMENT": None,
    # Static paths of your own stylesheets, loaded after ours.
    "STYLES": [],
    # Sections of model labels and links. All models, by app, without one.
    "SIDEBAR": None,
    # What the sidebar has besides the links: "search" (Ctrl K), "find" and "theme". Or the
    # dotted path to a function of the request that returns them.
    "SIDEBAR_TOOLS": ("search", "find", "theme"),
    # An icon for a model or an app, by label: {"shop.Order": "receipt"}. A guess
    # without one.
    "ICONS": {},
    # Dotted path to a function that returns the parts of the home page.
    "HOME": None,
    # Models the search box covers, as labels. All with search_fields, without one.
    "SEARCH": None,
    # Maps for GeoDjango: "tiles" is the address of a tile server and
    # "attribution" its credit, as HTML. "center" is [latitude, longitude] and
    # "zoom" where an empty map starts, and "max_zoom" the closest there is.
    "MAP": {},
    # Whether the history keeps the old and new values of what changed, and not only the
    # names of the fields, as Django's does.
    "HISTORY_VALUES": False,
    # Seconds between looks at whether what HOME returns has changed. None turns it off.
    "HOME_REFRESH": 30,
    # Seconds without a key or the mouse until an open page stops asking for news. None
    # for never, such as for a screen that nobody touches.
    "LIVE_IDLE": 15 * 60,
    # Who else has an object open, and what changed in a list. "poll" asks the
    # server every few seconds. "stream" also hears about changes at once, from a
    # second process. False turns it off. See live.py and hints.py.
    "LIVE": "poll",
    # For "stream": the database, in DATABASES, to listen on. It has to be the same one
    # as "default", but not through a connection pooler.
    "LIVE_DATABASE": "default",
    # For "stream": the address of a Redis server, such as "redis://localhost:6379". Used
    # instead of PostgreSQL to tell the second process, so that any database will do.
    "LIVE_REDIS": None,
}


def get(name):
    return getattr(settings, "BACKROOM", {}).get(name, DEFAULTS[name])


def environment():
    """The text and the kind of label."""
    value = get("ENVIRONMENT")
    if not value:
        return None
    text, kind = (value, "warning") if isinstance(value, str) else value
    return {"text": text, "kind": kind}


def address(path):
    """A static file's address. Full addresses, and those from the root, stay."""
    if not path or re.match(r"(https?:)?/", str(path)):
        return path
    return static(path)


def add_icons(app_list, model_admins):
    """To what ``AdminSite.get_app_list()`` returned, which a project can override."""
    for app in app_list:
        for item in app["models"]:
            if model := item.get("model"):
                item["icon"] = icons.for_model(
                    model, model_admins.get(model), get("ICONS")
                )
    return app_list


def sidebar_tools(request):
    chosen = get("SIDEBAR_TOOLS")
    if isinstance(chosen, str):
        chosen = import_string(chosen)(request)
    return chosen or ()


def sidebar(request, app_list):
    """
    Resolve the sidebar for this user; ``app_list`` is already filtered. ``None`` if they
    don't get one.
    """
    sections = _sections(request, app_list)
    if sections is None:
        return None
    items = [item for section in sections for item in section["items"]]
    around = [
        str(item["url"])
        for item in items
        if item["url"] != "/" and request.path.startswith(str(item["url"]))
    ]
    # A map of the trucks can have a link of its own, below the address of their list.
    closest = max(around, key=len, default=None)
    for item in items:
        item["is_current"] = str(item["url"]) == closest
    return sections


def _sections(request, app_list):
    chosen = get("SIDEBAR")
    if isinstance(chosen, str):
        chosen = import_string(chosen)(request)
    if chosen is False:
        return None
    if chosen is None:
        return [
            {
                "title": app["name"],
                "items": [
                    {
                        "label": item["name"],
                        "url": item["admin_url"],
                        "icon": item.get("icon"),
                    }
                    for item in app["models"]
                    if item["admin_url"]
                ],
            }
            for app in app_list
        ]

    models = {
        item["model"]._meta.label_lower: item
        for app in app_list
        for item in app["models"]
        if item["admin_url"]
    }
    sections = []
    for section in chosen:
        items = []
        for item in section["items"]:
            if isinstance(item, str):
                if model := models.get(item.lower()):
                    items.append(
                        {
                            "label": model["name"],
                            "url": model["admin_url"],
                            "icon": model.get("icon"),
                        }
                    )
            elif _allowed(item, request):
                # These may lead outside this interface, so load them in full.
                items.append(
                    {
                        "label": item["label"],
                        "url": item["url"],
                        "icon": item.get("icon", "link"),
                        "outside": True,
                    }
                )
        if items:
            sections.append({"title": section.get("title", ""), "items": items})
    return sections


def _allowed(item, request):
    """``permission`` is a permission name, or a function taking the request."""
    permission = item.get("permission")
    if permission is None:
        return True
    if isinstance(permission, str):
        if ":" not in permission:
            return request.user.has_perm(permission)
        permission = import_string(permission.replace(":", "."))
    return permission(request)
