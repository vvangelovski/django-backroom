"""
What ``manage.py backroom_audit`` lists: who draws each page of each model, and why. See
docs/reference/audit.md.

It looks at what's registered, as the system checks do, and not at one address. So it says
what ``site_urls()`` does with a site, or would do. It opens no page and asks the database
nothing.
"""

from django.urls import get_resolver

from . import compat
from .checks import source_of

# Goes up when something in the JSON is renamed, removed or means something else.
VERSION = 1

# For each page: its name in ``django_pages``, whether it's in a pop-up, the views of
# ``ModelAdmin`` that lead to it, its names among the addresses, and what to call it.
FORM_VIEWS = ["add_view", "change_view", "changeform_view"]
PAGES = {
    "list": ("list", False, ["changelist_view"], ["changelist"], "list"),
    "form": ("form", False, FORM_VIEWS, ["add", "change"], "form"),
    "form_popup": ("form", True, FORM_VIEWS, ["add", "change"], "form in a pop-up"),
    "delete": ("delete", False, ["delete_view"], ["delete"], "delete page"),
    "history": ("history", False, ["history_view"], ["history"], "history"),
}


def load_addresses():
    """
    A site may be made, or filled, by a module that only the addresses import. Returns the
    errors.
    """
    try:
        _ = get_resolver().url_patterns
    except Exception as error:
        return [error]
    return []


def path_of_class(cls):
    return f"{cls.__module__}.{cls.__qualname__}"


def label_of(model):
    return model._meta.app_label, model._meta.object_name


def report(sites=None, problems=None):
    """
    Everything the command says. Errors are added to ``problems``, which can have some
    from before. The report only names their class, since a message can have a path in it.
    """
    problems = [] if problems is None else problems
    errors = [failure(error) for error in problems]
    sites = compat.registered_sites() if sites is None else sites
    found, models, count = [], set(), 0
    for name, cls, admins in sorted(map(contents, sites), key=lambda site: site[:3]):
        for label, model_admin in admins.items():
            count += 1
            models.add(model_admin.model)
            place = {"site": name, "site_class": cls, "app": label[0]}
            place.update(model=label[1], admin=path_of_class(type(model_admin)))
            try:
                addresses = compat.page_addresses(model_admin)
            except Exception as error:
                problems.append(error)
                errors.append(failure(error, name, label))
                continue
            for page in PAGES:
                try:
                    entry = describe(model_admin, page, addresses)
                except Exception as error:
                    problems.append(error)
                    errors.append(failure(error, name, label, page))
                else:
                    found.append({**place, "page": page, **entry})
    renderers = [entry["renderer"] for entry in found]
    models = sorted(models, key=lambda model: model._meta.label)
    return {
        "version": VERSION,
        "scope": "registrations",
        "complete": not errors,
        "summary": {
            "sites": len(sites),
            "models": count,
            "pages": len(found),
            "backroom": renderers.count("backroom"),
            "django": renderers.count("django"),
            "none": renderers.count("none"),
            "review": sum(entry["review"] for entry in found),
            "uncertain": sum(not entry["certain"] for entry in found),
        },
        "errors": errors,
        "site_wide_templates": compat.ignored_templates(models),
        "pages": found,
    }


class ByLabel(dict):
    """Compares by its keys, to put two sites of the same name and class in order."""

    def __lt__(self, other):
        return list(self) < list(other)


def contents(site):
    admins = {label_of(model): one for model, one in compat.model_admins(site)}
    cls = path_of_class(type(site))
    return site.name, cls, ByLabel(sorted(admins.items(), key=lambda item: item[0]))


def failure(error, site=None, label=(None, None), page=None):
    app, model = label
    return {
        "site": site,
        "app": app,
        "model": model,
        "page": page,
        "error": type(error).__name__,
    }


def describe(model_admin, page, addresses):
    """The part of an entry that's about one page."""
    name, is_popup, views, names, _title = PAGES[page]
    cls = type(model_admin)
    chosen = getattr(model_admin, "django_pages", None)
    custom = compat.django_page_reasons(model_admin, name)
    is_djangos = compat.is_djangos_page(name, chosen, lambda: custom, is_popup)
    decision, base = who_decided(model_admin, chosen, is_djangos)
    added = ", ".join(custom)
    review = False
    if not any(one in addresses for one in names):
        renderer = "none"
        reason = "get_urls() leaves out its address."
        step = "Nothing to do, if that's on purpose."
    elif is_djangos:
        renderer = "django"
        if decision == "automatic":
            review = True
            reason = f"Backroom's page can't show {added}."
            step = (
                "Replace what that adds, or keep Django's page on purpose with "
                f"django_pages = [{name!r}]."
            )
        else:
            reason = f"django_pages of {base.__name__} asks for it."
            step = f"Nothing to do. For Backroom's page, take {name!r} out of it."
    else:
        renderer = "backroom"
        if decision == "default" and custom:
            review = True
            reason = f"Pop-ups are Backroom's, even if the form isn't. It leaves out {added}."
            step = (
                "Open it from another form. If something is missing, set "
                "django_pages = ['form']."
            )
        elif decision == "default":
            reason = "Nothing here needs Django's page."
            step = "Nothing to do."
        elif not custom:
            reason = f"django_pages of {base.__name__} doesn't ask for Django's."
            step = "Nothing to do."
        elif decision == "inherited" and (
            unseen := [one for one in custom if is_unseen(cls, one, base)]
        ):
            review = True
            reason = (
                f"It leaves out {', '.join(unseen)}, because django_pages is inherited "
                f"from {base.__name__}."
            )
            step = (
                "Look at the page. Then set django_pages on the class itself: [] if "
                f"nothing is missing, or [{name!r}] for Django's."
            )
        else:
            reason = f"It leaves out {added}, as django_pages of {base.__name__} says."
            step = "Nothing to do."
    own = [f"{view}()" for view in compat.own_methods(model_admin, views)]
    if any(addresses.get(one) for one in names):
        own.append("a view from get_urls()")
    if own and renderer != "none":
        reason += f" But {' and '.join(own)} can answer with something else."
        if not review:
            step = "Open the page, also as someone who would get another answer."
    return {
        "renderer": renderer,
        "decision": decision,
        "decided_by": path_of_class(base) if base else None,
        "customizations": [
            {"name": one, "defined_in": source and path_of_class(source)}
            for one in custom
            for source in [source_of(cls, one)]
        ],
        "certain": not own,
        "review": review,
        "reason": reason,
        "next_step": step,
    }


def who_decided(model_admin, chosen, is_djangos):
    """How, and the class that has ``django_pages`` if that did."""
    if chosen is None:
        return "automatic" if is_djangos else "default", None
    cls = type(model_admin)
    base = source_of(cls, "django_pages")
    if "django_pages" in vars(model_admin) or base is cls:
        return "explicit", cls
    return "inherited", base


def is_unseen(cls, name, base):
    """
    Whether who set ``django_pages`` on ``base`` can't have known about this: it's from a
    class below, or a template for one app or model. Check W004 only names the first.
    """
    source = source_of(cls, name)
    return source is None or source in cls.__mro__[: cls.__mro__.index(base)]


def counted(number, word):
    return f"{number} {word}{'' if number == 1 else 's'}"


def as_text(found):
    summary = found["summary"]
    totals = [f"{summary['backroom']} Backroom's", f"{summary['django']} Django's"]
    if summary["none"]:
        totals.append(f"{summary['none']} without an address")
    lines = [
        "Who draws each page, going by what's registered. This doesn't "
        "prove that a page works: open those that matter.",
        "",
        f"{counted(summary['sites'], 'site')}, {counted(summary['models'], 'model')}, "
        f"{counted(summary['pages'], 'page')}: {', '.join(totals)}.",
    ]
    if found["errors"]:
        lines += ["", "Not complete. These failed:"]
        for error in found["errors"]:
            place = "ROOT_URLCONF"
            if error["model"]:
                place = f"{error['site']}: {error['app']}.{error['model']}"
            if error["page"]:
                place += f", {PAGES[error['page']][-1]}"
            lines.append(f"  {place}: {error['error']}")
    if found["site_wide_templates"]:
        lines += [
            "",
            "Backroom uses none of these templates for the whole admin, on any page "
            "(check backroom.W003):",
            *(f"  {name}" for name in found["site_wide_templates"]),
        ]
    review, chosen, own, rest = [], [], [], []
    for entry in found["pages"]:
        if entry["review"]:
            review.append(entry)
        elif not entry["certain"]:
            own.append(entry)
        elif entry["renderer"] != "backroom":
            chosen.append(entry)
        else:
            rest.append(entry)
    for heading, entries in [
        ("Look at these", review),
        ("Up to the project's own code", own),
        ("Django's by choice, or without an address", chosen),
    ]:
        if entries:
            lines += ["", f"{heading} ({len(entries)})", *grouped(entries)]
    if rest:
        lines += ["", f"Backroom's, with nothing to do ({len(rest)})"]
        models = {}
        for entry in rest:
            place = f"{entry['site']}: {entry['app']}.{entry['model']}"
            models.setdefault((place, entry["site_class"]), []).append(entry["page"])
        for (place, _cls), pages in models.items():
            titles = ", ".join(PAGES[page][-1] for page in pages)
            lines.append(f"  {place}: {titles}")
    return "\n".join(lines)


def grouped(entries):
    """Often one base class is the reason for dozens of models."""
    groups = {}
    for entry in entries:
        key = [entry[name] for name in ("site", "page", "renderer", "reason")]
        key.append(entry["next_step"])
        label = f"{entry['app']}.{entry['model']}"
        groups.setdefault(tuple(key), []).append(label)
    whose = {"backroom": "Backroom's", "django": "Django's", "none": "no address"}
    for (site, page, renderer, reason, step), labels in groups.items():
        yield f"  {site}: {', '.join(labels)}, {PAGES[page][-1]}: {whose[renderer]}"
        yield f"    {reason}"
        yield f"    {step}"
