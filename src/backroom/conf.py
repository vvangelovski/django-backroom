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
from functools import lru_cache
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import checks
from django.core.exceptions import SuspiciousFileOperation
from django.template import TemplateDoesNotExist, engines
from django.template.backends.django import DjangoTemplates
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

DEFAULTS = {
    # Brand colour, as #rrggbb. The whole palette is derived from it.
    "ACCENT": "#0b6157",
    # Static file path or URL. The site header text is used without one.
    "LOGO": None,
    # Which copy of the site this is, such as "Staging", shown at the top of each page.
    # ("Production", "danger") also picks one of the colours for labels.
    "ENVIRONMENT": None,
    # Static paths of your own stylesheets, loaded after ours.
    "STYLES": [],
    # Sections of model labels and links. All models, by app, without one.
    "SIDEBAR": None,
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


def sidebar(request, app_list):
    """Resolve the sidebar for this user; ``app_list`` is already filtered."""
    sections = _sections(request, app_list)
    for section in sections:
        for item in section["items"]:
            item["is_current"] = request.path.startswith(str(item["url"])) and (
                item["url"] != "/"
            )
    return sections


def _sections(request, app_list):
    chosen = get("SIDEBAR")
    if isinstance(chosen, str):
        chosen = import_string(chosen)(request)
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


def check_settings(app_configs, **kwargs):
    config = getattr(settings, "BACKROOM", {})
    problems = [
        checks.Warning(
            f"BACKROOM has an unknown setting: {name!r}.",
            hint=f"Known settings are {', '.join(DEFAULTS)}.",
            id="backroom.W001",
        )
        for name in config
        if name not in DEFAULTS
    ]
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(get("ACCENT"))):
        problems.append(
            checks.Error(
                "BACKROOM['ACCENT'] must be a colour written as #rrggbb.",
                id="backroom.E001",
            )
        )
    value = get("ENVIRONMENT")
    is_pair = isinstance(value, (list, tuple)) and len(value) == 2
    if value and not isinstance(value, str) and not (is_pair and value[1] in LABELS):
        problems.append(unknown_label("BACKROOM['ENVIRONMENT']", value))
    # What a function returns isn't known before there's a request.
    sidebar_setting = get("SIDEBAR") or []
    if isinstance(sidebar_setting, str):
        sidebar_setting = []
    links = [
        item
        for section in sidebar_setting
        for item in section.get("items", [])
        if not isinstance(item, str)
    ]
    chosen = [*get("ICONS").values(), *(item.get("icon", "link") for item in links)]
    problems += [unknown_icon("BACKROOM", icon) for icon in chosen if icon_is_bad(icon)]
    for section in sidebar_setting:
        for item in section.get("items", []):
            if isinstance(item, str):
                try:
                    apps.get_model(item)
                except (LookupError, ValueError):
                    problems.append(
                        checks.Error(
                            f"BACKROOM['SIDEBAR'] names {item!r}, "
                            "which is not an installed model.",
                            hint="Write models as 'app_label.ModelName'.",
                            id="backroom.E002",
                        )
                    )
            elif not {"label", "url"} <= item.keys():
                problems.append(
                    checks.Error(
                        "A link in BACKROOM['SIDEBAR'] needs 'label' and 'url'.",
                        id="backroom.E003",
                    )
                )
    return problems


def unknown_label(place, value, obj=None):
    return checks.Error(
        f"{place} has a colour that Backroom doesn't know: {value!r}.",
        hint=f"Choose from {', '.join(LABELS)}.",
        obj=obj,
        id="backroom.E009",
    )


def icon_is_bad(icon):
    return isinstance(icon, str) and not icons.is_known(icon)


def unknown_icon(place, icon, obj=None):
    return checks.Warning(
        f"{place} names an icon that Backroom doesn't have: {icon!r}.",
        hint=(
            "Paste the shapes between <svg> and </svg> of an icon from lucide.dev "
            f"instead, or choose from: {', '.join(icons.shipped())}."
        ),
        obj=obj,
        id="backroom.W005",
    )


DJANGOS_JQUERY = ("admin/js/vendor/", "admin/js/jquery.init.js")

NO_TEMPLATES = (
    "Backroom's pages have their own templates. For extra buttons and content, see "
    "row_actions, object_actions and BACKROOM['HOME'], or extend Backroom's templates."
)


DJANGO_PAGE = (
    "Set django_pages = [] on the class to use Backroom's page without it, or add to "
    "that page with a template of your own, backroom/<app>/<model>/%s.html. See "
    "row_actions, object_actions and BACKROOM['HOME'] for what can replace it. To "
    "keep Django's page and hide this message, list it: django_pages = ['%s']."
)


def check_templates(app_configs, **kwargs):
    """Point out replaced admin templates, which Backroom's pages don't use."""
    from .compat import ignored_templates, model_admins, registered_sites

    models = {model for site in registered_sites() for model, _ in model_admins(site)}
    names = ignored_templates(sorted(models, key=lambda model: model._meta.label))
    if not names:
        return []
    return [
        checks.Warning(
            f"Backroom doesn't use these admin templates: {', '.join(names)}.",
            hint=NO_TEMPLATES,
            id="backroom.W003",
        )
    ]


def check_engines(app_configs, **kwargs):
    """Another template engine that comes first may take our templates for its own."""
    for engine in engines.all():
        try:
            engine.get_template("backroom/base.html")
        except TemplateDoesNotExist:
            continue
        except Exception as error:
            if isinstance(engine, DjangoTemplates):
                raise
            reason = f" ({error})"
        else:
            reason = ""
        if isinstance(engine, DjangoTemplates):
            break
        return [
            checks.Error(
                f"The template engine {engine.name!r} in TEMPLATES takes Backroom's "
                f"templates, which are written for Django's{reason}.",
                hint="Put Django's engine first, or have the other one leave out "
                "templates that start with 'backroom/', as it does with 'admin/'.",
                id="backroom.E010",
            )
        ]
    return []


def check_model_admins(app_configs, **kwargs):
    """Point out customisations that Backroom can't use, or that are mistyped."""
    from . import actions
    from .compat import (
        CUSTOM_PAGES,
        SITE_TEMPLATES,
        django_page_reasons,
        has_template,
        ignored_overrides,
        model_admins,
        registered_sites,
        replaced_templates,
    )

    problems = []
    seen = set()
    # Often a package's base class has the reason, for dozens of others.
    left_to_django = {}
    own_filters = {}
    scripts = {}
    globals_ = {}
    has_own_base = bool(replaced_templates(["admin/base.html", "admin/base_site.html"]))
    for site in registered_sites():
        if names := ignored_overrides(site):
            problems.append(
                checks.Warning(
                    f"Backroom doesn't use {', '.join(names)}.",
                    hint=NO_TEMPLATES,
                    obj=type(site),
                    id="backroom.W002",
                )
            )
        for name in SITE_TEMPLATES:
            if has_template(site, name):
                problems.append(
                    checks.Warning(
                        f"The page that {name} is for is Django's own, because "
                        "Backroom's can't use that template.",
                        hint=f"To use Backroom's page, remove {name} from the class. If "
                        f"it's a package's, set {name} = None on a subclass.",
                        obj=type(site),
                        id="backroom.W004",
                    )
                )
        for _model, model_admin in model_admins(site):
            cls = type(model_admin)
            if cls in seen:
                continue
            seen.add(cls)
            if names := ignored_overrides(model_admin):
                problems.append(
                    checks.Warning(
                        f"Backroom doesn't use {', '.join(names)}.",
                        hint=NO_TEMPLATES,
                        obj=cls,
                        id="backroom.W002",
                    )
                )
            if icon_is_bad(icon := getattr(model_admin, "icon", None)):
                problems.append(unknown_icon(cls.__name__, icon, cls))
            if getattr(model_admin, "django_pages", None) is None:
                for page in CUSTOM_PAGES:
                    if names := django_page_reasons(model_admin, page):
                        sources = tuple(source_of(cls, name) for name in names)
                        key = (page, tuple(names), sources)
                        left_to_django.setdefault(key, []).append(cls)
            for name in boxes_without_jquery(model_admin):
                problems.append(
                    checks.Warning(
                        f"The box {name} won't work, because its scripts need the "
                        "jQuery of Django's admin.",
                        hint="Use another widget for it, such as autocomplete_fields. "
                        "Or keep Django's page, with django_pages = ['form'].",
                        obj=cls,
                        id="backroom.W008",
                    )
                )
            for path, source in scripts_without_jquery(model_admin):
                scripts.setdefault(path, []).append(source)
            if has_own_base:
                for path in scripts_with_a_global(model_admin):
                    globals_.setdefault(path, cls.__name__)
            for found in filters_with_templates(model_admin):
                own_filters.setdefault(found, cls)
            for admin in [cls, *model_admin.inlines]:
                labels = getattr(admin, "status_labels", None) or {}
                for name, kinds in labels.items():
                    if callable(kinds):
                        continue
                    for kind in kinds.values():
                        if kind not in LABELS and kind is not None:
                            place = f"status_labels for {name!r}"
                            problems.append(unknown_label(place, kind, admin))
                rules = getattr(admin, "conditional_fields", None) or {}
                if not isinstance(rules, dict) or not all(
                    isinstance(rule, dict) for rule in rules.values()
                ):
                    problems.append(
                        checks.Error(
                            "conditional_fields must map a field to a dictionary "
                            "of the values other fields need.",
                            hint='For example {"reason": {"status": "rejected"}}.',
                            obj=admin,
                            id="backroom.E004",
                        )
                    )
                ordering = getattr(admin, "ordering_field", None)
                if ordering and admin.fields and ordering not in admin.fields:
                    problems.append(
                        checks.Error(
                            f"ordering_field is {ordering!r}, which isn't in fields.",
                            hint="Add it to fields. It won't be shown.",
                            obj=admin,
                            id="backroom.E005",
                        )
                    )
                if ordering and getattr(admin, "per_page", None):
                    problems.append(
                        checks.Error(
                            "ordering_field and per_page can't be combined, because "
                            "rows can't be dragged to another page.",
                            obj=admin,
                            id="backroom.E006",
                        )
                    )
                if getattr(admin, "detail_actions", None) is not None:
                    problems.append(
                        checks.Warning(
                            "detail_actions is now called object_actions.",
                            hint="Rename it. The old name stops working in 0.1.0.",
                            obj=admin,
                            id="backroom.W007",
                        )
                    )
                for name in actions.names(admin, "row") + actions.names(
                    admin, "object"
                ):
                    if not callable(getattr(admin, name, None)):
                        problems.append(
                            checks.Error(
                                f"There is no method named {name!r} for this action.",
                                obj=admin,
                                id="backroom.E007",
                            )
                        )
    for path, sources in scripts.items():
        names = list(dict.fromkeys(sources))
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        problems.append(
            checks.Warning(
                f"The script {path} of {', '.join(names[:3])}{more} uses "
                "django.jQuery, which Backroom's pages don't have.",
                hint="Look on the page for what it does. The guide 'An admin with a "
                "lot of jQuery' shows how to replace it, or bring jQuery along.",
                id="backroom.W009",
            )
        )
    for path, source in globals_.items():
        problems.append(
            checks.Warning(
                f"The script {path} of {source} uses a global $ or jQuery, and nothing "
                "that Backroom loads brings it.",
                hint="Your template for Django's admin may have brought it. Name it in "
                "class Media too, before this script. See the guide 'An admin with a "
                "lot of jQuery'.",
                id="backroom.W010",
            )
        )
    for found, cls in own_filters.items():
        problems.append(
            checks.Info(
                f"The filter {found.__name__} has a template of its own, "
                f"{found.template}.",
                hint="Backroom only uses it if the filter's choices aren't ordinary "
                "links. Otherwise it lists the links itself. Look at the filter, and "
                "see if something is missing.",
                obj=cls,
                id="backroom.I001",
            )
        )
    for (page, names, sources), classes in left_to_django.items():
        pages, cls = f"The {page} page is", classes[0]
        if len(classes) > 1:
            some = ", ".join(cls.__name__ for cls in classes[:3])
            more = f" and {len(classes) - 3} more" if len(classes) > 3 else ""
            pages = f"The {page} pages of {some}{more} are"
            cls = next(filter(None, sources), cls)
        problems.append(
            checks.Warning(
                f"{pages} Django's own, because Backroom's can't show "
                f"{', '.join(names)}.",
                hint=DJANGO_PAGE % (page, page),
                obj=cls,
                id="backroom.W004",
            )
        )
    return problems


def filters_with_templates(model_admin):
    from .compat import FieldListFilter
    from .packages import is_autocomplete_filter

    for item in getattr(model_admin, "list_filter", None) or ():
        found = item[1] if isinstance(item, (list, tuple)) and len(item) > 1 else item
        template = getattr(found, "template", None)
        if (
            isinstance(found, type)
            and template
            and template != FieldListFilter.template
            # Its forms are drawn by us, and nothing is missing.
            and not found.__module__.startswith("rangefilter.")
            and not is_autocomplete_filter(found)
        ):
            yield found


def needs_djangos_jquery(scripts):
    return any(
        str(getattr(asset, "_path", asset)).startswith(DJANGOS_JQUERY)
        for asset in scripts
    )


def boxes_of(admin):
    """``(name, widget)`` for the boxes we'd show as they are."""
    from . import light
    from .widgets import make_array_input, replacement_for

    widgets = {}
    # The settings of django-constance have no model behind them.
    for field in getattr(admin.model._meta, "get_fields", list)():
        # A package's field may bring its own box.
        if hasattr(field, "formfield") and not is_ours_or_djangos(field):
            try:
                widgets[f"{admin.model.__name__}.{field.name}"] = (
                    field.formfield().widget
                )
            except Exception:  # noqa: S112
                continue  # Nothing to edit, or it needs the form.
    for name, field in getattr(admin.form, "base_fields", {}).items():
        widgets[f"{admin.form.__name__}.{name}"] = field.widget
    for options in (admin.formfield_overrides or {}).values():
        widget = options.get("widget")
        if widget is not None:
            widget = widget() if isinstance(widget, type) else widget
            widgets[f"{type(widget).__name__} in formfield_overrides"] = widget
    for name, widget in widgets.items():
        widget = getattr(widget, "widget", widget)
        if not (
            is_ours_or_djangos(widget)
            or replacement_for(widget)
            or light.make_for(widget)
            or make_array_input(widget)
        ):
            yield name, widget


def is_ours_or_djangos(thing):
    return type(thing).__module__.startswith(("django.", "backroom."))


def has_our_form(model_admin):
    from .compat import django_page_reasons

    chosen = getattr(model_admin, "django_pages", None)
    if chosen is not None:
        return "form" not in chosen
    return not django_page_reasons(model_admin, "form")


def scripts_of(thing):
    """
    A project may work out its ``media`` with ``static()``. With hashed files, that fails
    until collectstatic has run, and a check mustn't get in the way of that.
    """
    try:
        return thing.media._js
    except Exception:
        return []


def boxes_without_jquery(model_admin):
    """Names of boxes whose scripts borrow the jQuery of Django's admin."""
    if not has_our_form(model_admin):
        return
    for admin in [model_admin, *model_admin.inlines]:
        for name, widget in boxes_of(admin):
            if needs_djangos_jquery(scripts_of(widget)):
                yield name


NEEDS_JQUERY = re.compile(r"\bdjango\s*\.\s*jQuery\b")
BRINGS_JQUERY = re.compile(
    r"\bdjango\s*\.\s*jQuery\s*=[^=]|\bwindow\.django\s*=[^=]|\bdjango\s*=\s*\{"
)


@lru_cache(maxsize=None)
def script_text(path):
    """What's in a script of the project's static files, or nothing if it isn't there."""
    if not apps.is_installed("django.contrib.staticfiles") or "//" in path:
        return ""
    from django.contrib.staticfiles import finders

    try:
        found = finders.find(path.lstrip("/"))
        return Path(found).read_text("utf-8", "replace") if found else ""
    except (OSError, SuspiciousFileOperation):
        return ""


def scripts_without_jquery(model_admin):
    """
    ``(path, where it's from)`` for scripts of the project and its packages that use the
    ``django.jQuery`` of Django's admin, and don't bring one along.
    """
    from .compat import is_kept, path_of

    if not has_our_form(model_admin):
        return
    admins = [model_admin]
    for inline in model_admin.inlines:
        admins.append(inline(model_admin.model, model_admin.admin_site))
    media = []
    for admin in admins:
        media.append((type(admin).__name__, scripts_of(admin)))
        media += [
            (name, scripts_of(widget))
            for name, widget in boxes_of(admin)
            if not needs_djangos_jquery(scripts_of(widget))  # Those have W008.
        ]
    # All of them are on the same page.
    paths = [path_of(asset) for _source, one in media for asset in one]
    if any(BRINGS_JQUERY.search(script_text(path)) for path in paths):
        return
    for source, one in media:
        for asset in filter(is_kept, one):
            if NEEDS_JQUERY.search(script_text(path_of(asset))):
                yield path_of(asset), source


# On its own, and not as part of a name or of a string such as "$(this)" in a comment.
USES_GLOBAL = re.compile(r"(?<![\w$.'\"`/])(?:\$|jQuery)\s*[.(]")
# As a parameter, a variable, or a jQuery that sets itself.
HAS_ITS_OWN = re.compile(
    r"function\s*\w*\s*\([^)]*\$|\(?\$\)?\s*=>|\$\s*=[^=]|function\s+\$|"
    r"import\s+\$|\bjQuery\s*=[^=]"
)


def scripts_with_a_global(model_admin):
    """The same for a ``$`` that only a template of Django's admin could have brought."""
    if not has_our_form(model_admin):
        return
    from .compat import is_kept, path_of

    media = scripts_of(model_admin)
    paths = [path_of(asset) for asset in media if is_kept(asset)]
    texts = [script_text(path) for path in paths]
    # One from another host can't be read. Its name has to do.
    if any("jquery" in path.lower() for path in paths) or any(
        HAS_ITS_OWN.search(text) and "fn.init" in text for text in texts
    ):
        return
    for path, text in zip(paths, texts):
        if USES_GLOBAL.search(text) and not HAS_ITS_OWN.search(text):
            yield path


def source_of(cls, name):
    """The class that sets this attribute, or None if ``name`` is a template's."""
    name = name.rstrip("()")
    return next((base for base in cls.__mro__ if name in vars(base)), None)
