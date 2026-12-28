"""
What ``manage.py check`` says about Backroom: mistakes in ``BACKROOM`` and in the options of
a ``ModelAdmin``, and what of a project's admin our pages can't use. See
docs/reference/checks.md.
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

from . import actions, conf, icons, light, pictures
from .compat import (
    CUSTOM_PAGES,
    SITE_TEMPLATES,
    FieldListFilter,
    ModelAdmin,
    django_page_reasons,
    has_template,
    ignored_overrides,
    ignored_templates,
    is_kept,
    model_admins,
    path_of,
    registered_sites,
)
from .conf import DEFAULTS, LABELS, PAGE_LABELS
from .packages import is_autocomplete_filter
from .replacing import replacement_for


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
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(conf.get("ACCENT"))):
        problems.append(
            checks.Error(
                "BACKROOM['ACCENT'] must be a colour written as #rrggbb.",
                id="backroom.E001",
            )
        )
    color = conf.get("SIDEBAR_COLOR")
    if color and not re.fullmatch(r"accent|#[0-9a-fA-F]{6}", str(color)):
        problems.append(
            checks.Error(
                "BACKROOM['SIDEBAR_COLOR'] must be \"accent\" or a colour written as #rrggbb.",
                id="backroom.E014",
            )
        )
    value = conf.get("ENVIRONMENT")
    is_pair = isinstance(value, (list, tuple)) and len(value) == 2
    if value and not isinstance(value, str) and not (is_pair and value[1] in LABELS):
        problems.append(unknown_label("BACKROOM['ENVIRONMENT']", value))
    tools = conf.get("SIDEBAR_TOOLS") or ()
    if not isinstance(tools, str) and set(tools) - set(DEFAULTS["SIDEBAR_TOOLS"]):
        problems.append(
            checks.Error(
                f"BACKROOM['SIDEBAR_TOOLS'] has something unknown: {list(tools)}.",
                hint=f"Choose from {', '.join(DEFAULTS['SIDEBAR_TOOLS'])}.",
                id="backroom.E012",
            )
        )
    # What a function returns isn't known before there's a request.
    sidebar_setting = conf.get("SIDEBAR") or []
    if isinstance(sidebar_setting, str):
        sidebar_setting = []
    links = [
        item
        for section in sidebar_setting
        for item in section.get("items", [])
        if not isinstance(item, str)
    ]
    chosen = [
        *conf.get("ICONS").values(),
        *(item.get("icon", "link") for item in links),
    ]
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
    problems, admins = [], []
    for site in registered_sites():
        problems += check_site(site)
        admins += [model_admin for _model, model_admin in model_admins(site)]
    for model_admin in admins:
        cls = type(model_admin)
        problems += unused(model_admin)
        if icon_is_bad(icon := getattr(model_admin, "icon", None)):
            problems.append(unknown_icon(cls.__name__, icon, cls))
        problems += check_boxes(model_admin)
        for admin in [cls, *model_admin.inlines]:
            problems += check_options(admin, model_admin)
    # A class can be registered for several models, and not all of it depends on them.
    problems = [p for i, p in enumerate(problems) if p not in problems[:i]]
    # One message for all the classes that something is true of. Often a package's base
    # class has the reason, for dozens of others.
    return [
        *problems,
        *check_scripts(admins),
        *check_filters(admins),
        *check_pages(admins),
        *check_inherited_pages(admins),
    ]


def named(model_admin):
    """What to call it in a message: its class, or its model if it has none of its own."""
    cls = type(model_admin)
    return model_admin.model if cls is ModelAdmin else cls


def unused(thing):
    """For an ``AdminSite`` or a ``ModelAdmin``."""
    if names := ignored_overrides(thing):
        yield checks.Warning(
            f"Backroom doesn't use {', '.join(names)}.",
            hint=NO_TEMPLATES,
            obj=type(thing),
            id="backroom.W002",
        )


def check_site(site):
    yield from unused(site)
    for name in SITE_TEMPLATES:
        if has_template(site, name):
            yield checks.Warning(
                f"The page that {name} is for is Django's own, because "
                "Backroom's can't use that template.",
                hint=f"To use Backroom's page, don't set {name}. If a package "
                f"does, set {name} = None on a subclass, or on the site after it.",
                obj=type(site),
                id="backroom.W004",
            )


def check_boxes(model_admin):
    for name in boxes_without_jquery(model_admin):
        yield checks.Warning(
            f"The box {name} won't work, because its scripts need the "
            "jQuery of Django's admin. Saving the form may lose what the box holds.",
            hint="Use another widget for it, such as autocomplete_fields. "
            "Or keep Django's page, with django_pages = ['form'] on a ModelAdmin class.",
            obj=named(model_admin),
            id="backroom.W008",
        )


def check_options(admin, model_admin):
    """Our own options, on the class of a ``ModelAdmin`` or of an inline."""
    for name, kinds in (getattr(admin, "status_labels", None) or {}).items():
        for kind in () if callable(kinds) else kinds.values():
            if kind not in LABELS and kind is not None:
                yield unknown_label(f"status_labels for {name!r}", kind, admin)
    rules = getattr(admin, "conditional_fields", None) or {}
    if not isinstance(rules, dict) or not all(
        isinstance(rule, dict) for rule in rules.values()
    ):
        yield checks.Error(
            "conditional_fields must map a field to a dictionary "
            "of the values other fields need.",
            hint='For example {"reason": {"status": "rejected"}}.',
            obj=admin,
            id="backroom.E004",
        )
    labels = getattr(admin, "page_labels", None) or {}
    if isinstance(labels, dict) and (unknown := labels.keys() - set(PAGE_LABELS)):
        yield checks.Error(
            f"page_labels has something unknown: {', '.join(sorted(map(str, unknown)))}.",
            hint=f"Choose from {', '.join(PAGE_LABELS)}.",
            obj=admin,
            id="backroom.E013",
        )
    ordering = getattr(admin, "ordering_field", None)
    if ordering and admin.fields and ordering not in pictures.flat(admin.fields):
        yield checks.Error(
            f"ordering_field is {ordering!r}, which isn't in fields.",
            hint="Add it to fields. It won't be shown.",
            obj=admin,
            id="backroom.E005",
        )
    if ordering and getattr(admin, "per_page", None):
        yield checks.Error(
            "ordering_field and per_page can't be combined, because "
            "rows can't be dragged to another page.",
            obj=admin,
            id="backroom.E006",
        )
    model = getattr(admin, "model", None) or model_admin.model
    for message, hint in pictures.problems(admin, model):
        yield checks.Error(message, hint=hint, obj=admin, id="backroom.E011")
    for name in actions.names(admin, "row") + actions.names(admin, "object"):
        if not callable(getattr(admin, name, None)):
            yield checks.Error(
                f"There is no method named {name!r} for this action.",
                obj=admin,
                id="backroom.E007",
            )


def first_three(names):
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    return f"{', '.join(names[:3])}{more}"


def check_scripts(admins):
    scripts = {}
    for model_admin in admins:
        for path, source in scripts_without_jquery(model_admin):
            scripts.setdefault(path, []).append(source)
    for path, sources in scripts.items():
        yield checks.Warning(
            f"The script {path} of {first_three(list(dict.fromkeys(sources)))} uses "
            "django.jQuery, which Backroom's pages don't have.",
            hint="Look on the page for what it does. The guide 'An admin with a "
            "lot of jQuery' shows how to replace it, or bring jQuery along.",
            id="backroom.W009",
        )


def check_filters(admins):
    filters = {}
    for model_admin in admins:
        for found in filters_with_templates(model_admin):
            filters.setdefault(found, type(model_admin))
    for found, cls in filters.items():
        yield checks.Info(
            f"The filter {found.__name__} has a template of its own, {found.template}.",
            hint="Backroom only uses it if the filter's choices aren't ordinary "
            'links, or if "All" is the only one. Otherwise it lists the links itself. Look at the filter, and '
            "see if something is missing.",
            obj=cls,
            id="backroom.I001",
        )


def check_pages(admins):
    """Pages that are left to Django."""
    left = {}
    for model_admin in admins:
        if getattr(model_admin, "django_pages", None) is not None:
            continue
        cls = type(model_admin)
        for page in CUSTOM_PAGES:
            if names := django_page_reasons(model_admin, page):
                sources = tuple(source_of(cls, name) for name in names)
                classes = left.setdefault((page, tuple(names), sources), [])
                if named(model_admin) not in classes:
                    classes.append(named(model_admin))
    for (page, names, sources), classes in left.items():
        pages, cls = f"The {page} page is", classes[0]
        if len(classes) > 1:
            some = first_three([one.__name__ for one in classes])
            pages = f"The {page} pages of {some} are"
            cls = next(filter(None, sources), cls)
        yield checks.Warning(
            f"{pages} Django's own, because Backroom's can't show {', '.join(names)}.",
            hint=DJANGO_PAGE % (page, page),
            obj=cls,
            id="backroom.W004",
        )


def check_inherited_pages(admins):
    """
    Whoever set ``django_pages`` on a base class can't have looked at what the classes
    below it add, now or later.
    """
    hidden = {}
    for model_admin in admins:
        cls = type(model_admin)
        chosen = getattr(model_admin, "django_pages", None)
        base = source_of(cls, "django_pages")
        if chosen is None or base in (None, cls):
            continue
        nearer = cls.__mro__[: cls.__mro__.index(base)]
        for page in [page for page in CUSTOM_PAGES if page not in chosen]:
            names = [
                name
                for name in django_page_reasons(model_admin, page)
                if source_of(cls, name) in nearer
            ]
            if names:
                key = (page, tuple(names), base)
                hidden.setdefault(key, {})[cls] = None
    for (page, names, base), classes in hidden.items():
        some = first_three([cls.__name__ for cls in classes])
        yield checks.Warning(
            f"The {page} page of {some} is Backroom's and leaves out {', '.join(names)}, "
            f"because django_pages is inherited from {base.__name__}.",
            hint="Set django_pages on the class itself: [] if nothing is missing on the "
            f"page, or ['{page}'] to keep Django's.",
            obj=next(iter(classes)),
            id="backroom.W004",
        )


def filters_with_templates(model_admin):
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
        ):
            yield name, widget


def is_ours_or_djangos(thing):
    return type(thing).__module__.startswith(("django.", "backroom."))


def has_our_form(model_admin):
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


# For check W009. It gets no exceptions for scripts that this mistakes for others: if it
# starts to need them, the check should go.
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
    # All of them are on the same page, but Django's own, which bring jQuery, aren't.
    paths = [path_of(asset) for _, one in media for asset in one if is_kept(asset)]
    if any(BRINGS_JQUERY.search(script_text(path)) for path in paths):
        return
    for source, one in media:
        for asset in filter(is_kept, one):
            if NEEDS_JQUERY.search(script_text(path_of(asset))):
                yield path_of(asset), source


def source_of(cls, name):
    """The class that sets this attribute, or None if ``name`` is a template's."""
    name = name.rstrip("()")
    return next((base for base in cls.__mro__ if name in vars(base)), None)
