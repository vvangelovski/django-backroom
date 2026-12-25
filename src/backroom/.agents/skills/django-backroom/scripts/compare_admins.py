"""
Opens every page of a project's admin twice, with Django's pages and with Backroom's, as people
with different permissions, and says where the answers differ.

    cd the project's folder, the one with manage.py
    python <this file> [--settings SETTINGS] [--users NAME ...] [--save] [app.Model ...]

Without models, it looks at all of them. Pages that the project or a package adds aren't opened.
If manage.py adds folders to Python's path, name them in PYTHONPATH.

Run it before you delete old views and templates: Django's pages need them too.

It needs "backroom" in INSTALLED_APPS, a superuser, and data to look at. urls.py can have either
admin, or both. Everything runs in a transaction that is taken back. Still, use a copy of the
data: the project's own code runs, and what it does elsewhere can't be taken back.
"""

import argparse
import logging
import os
import re
import sys
import types
from contextlib import contextmanager, nullcontext
from html.parser import HTMLParser
from importlib import import_module
from pathlib import Path

# As in Django's admin, "nobody" is staff without any permission.
STAND_INS = {"viewer": ["view"], "editor": ["view", "add", "change"], "nobody": []}
OBJECTS, CHOICES = 2, 6


def main():
    options = read_options()
    set_up(options.settings)
    from django.conf import settings
    from django.contrib.admin.sites import all_sites
    from django.test.utils import setup_test_environment
    from django.urls import NoReverseMatch, reverse

    # Import what urls.py imports, so that every model is registered.
    import_module(root_urlconf())
    sort_out_names(options)
    logging.disable(logging.CRITICAL)  # Refused pages are part of the plan.
    reports = []
    # Among other things, this keeps emails from being sent.
    setup_test_environment(debug=settings.DEBUG)
    with undone(), unscoped():
        for site in sorted(all_sites, key=lambda site: site.name):
            try:
                address = reverse(f"{site.name}:index")
            except NoReverseMatch:
                continue
            reports.append(Comparison(site, address, options).run())
    if not reports:
        sys.exit("No admin found in urls.py.")
    sys.exit(0 if all(reports) else 1)


def read_options():
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    parser.add_argument("models", nargs="*", metavar="app.Model")
    parser.add_argument("--settings", help="like manage.py's")
    parser.add_argument(
        "--users", nargs="+", default=[], help="staff accounts to look as, too"
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="also save objects unchanged. This runs the project's save() and signals",
    )
    return parser.parse_args()


def sort_out_names(options):
    """After --users, models look like more names."""
    from django.apps import apps

    labels = {model._meta.label for model in apps.get_models()}
    options.models += [name for name in options.users if name in labels]
    options.users = [name for name in options.users if name not in labels]


def set_up(settings):
    import django

    sys.path.insert(0, str(Path.cwd()))
    if not settings and "DJANGO_SETTINGS_MODULE" not in os.environ:
        manage = Path("manage.py")
        text = manage.read_text("utf-8") if manage.is_file() else ""
        found = re.search(r"DJANGO_SETTINGS_MODULE\W+([\w.]+)", text)
        if not found:
            sys.exit("Name the project's settings with --settings.")
        settings = found[1]
    if settings:
        os.environ["DJANGO_SETTINGS_MODULE"] = settings
    try:
        django.setup()
    except ModuleNotFoundError as error:
        sys.exit(
            f"{error}. If manage.py adds folders to Python's path, name them in "
            "PYTHONPATH and try again."
        )


def root_urlconf():
    from django.conf import settings

    return settings.ROOT_URLCONF


@contextmanager
def undone():
    """Takes back what happens in here, in every database."""
    from django.db import connections, transaction

    blocks = [(alias, transaction.atomic(using=alias)) for alias in connections]
    for _alias, block in blocks:
        block.__enter__()
    try:
        yield
    finally:
        for alias, block in reversed(blocks):
            transaction.set_rollback(True, using=alias)
            block.__exit__(None, None, None)


def unscoped():
    """Lets this script look at objects where django-scopes guards them."""
    try:
        from django_scopes import scopes_disabled
    except ImportError:
        return nullcontext()
    return scopes_disabled()


def scoped():
    """Turns that on again for a request, which has to choose its scope by itself."""
    try:
        from django_scopes import scope
    except ImportError:
        return nullcontext()
    return scope()


def keep_urlconf(get_response):
    """Middleware, for projects whose own picks other addresses, as django-hosts does."""
    from django.conf import settings

    def middleware(request):
        if getattr(request, "urlconf", None):
            request.urlconf = settings.ROOT_URLCONF
        return get_response(request)

    return middleware


def answering(urlconf):
    from django.conf import settings
    from django.test.utils import override_settings

    # By a name of its own, as this file is __main__.
    module = sys.modules.setdefault("compare_admins_middleware", types.ModuleType("m"))
    module.keep_urlconf = keep_urlconf
    name = "compare_admins_middleware.keep_urlconf"
    middleware = [one for one in settings.MIDDLEWARE if one != name]
    return override_settings(ROOT_URLCONF=urlconf, MIDDLEWARE=[*middleware, name])


class Comparison:
    def __init__(self, site, address, options):
        self.site, self.address, self.options = site, address, options
        self.models = [
            model
            for model in site._registry
            if not options.models or model._meta.label in options.models
        ]
        self.same = 0
        self.different, self.broken, self.left = [], [], {}
        self.empty = []

    def run(self):
        total = len(self.site._registry)
        print(f"\n{self.address} ({len(self.models)} of {total} models)")
        self.urlconfs = [self.urlconf("django"), self.urlconf("backroom")]
        superuser = self.superuser()
        addresses = None
        for name, user in self.people(superuser):
            with undone():
                if user is None:
                    user = stand_in(superuser, STAND_INS[name])
                    if user is None:
                        print(f"  Can't make a {name} of {superuser}. Use --users.")
                        continue
                answers = []
                for urlconf in self.urlconfs:
                    with answering(urlconf):
                        visitor = Visitor(user)
                        if addresses is None:
                            self.check_the_way_in(visitor, urlconf)
                            addresses = list(self.addresses(visitor))
                        kind = urlconf.rpartition("_")[2].capitalize()
                        note = f"  … {len(addresses)} pages as {name}, {kind}'s"
                        print(note, file=sys.stderr, flush=True)
                        answers.append([visitor.look(url) for url, _ in addresses])
                self.check_whose(answers[1])
                self.compare(name, addresses, *answers)
                if self.options.save and name == "superuser":
                    self.save_unchanged(user, addresses)
        return self.report()

    def urlconf(self, kind):
        """The project's own addresses, with one of the admins put in front."""
        from django.urls import path

        from backroom import site_urls

        project = import_module(root_urlconf())
        module = types.ModuleType(f"compare_admins_{kind}")
        for name in ("handler400", "handler403", "handler404", "handler500"):
            if hasattr(project, name):
                setattr(module, name, getattr(project, name))
        urls = self.site.urls if kind == "django" else site_urls(self.site)
        module.urlpatterns = [path(self.address[1:], urls), *project.urlpatterns]
        sys.modules[module.__name__] = module
        return module.__name__

    def superuser(self):
        from django.contrib.auth import get_user_model

        users = get_user_model()._default_manager
        found = users.filter(is_superuser=True, is_active=True).order_by("pk")
        # One made by a script may not be allowed into the admin.
        user = next((user for user in found if getattr(user, "is_staff", True)), None)
        if user is None:
            sys.exit(
                "There's no active superuser with is_staff, whom the admin would let in. "
                "Create one first."
            )
        return user

    def people(self, superuser):
        from django.contrib.auth import get_user_model

        users = get_user_model()
        yield "superuser", superuser
        for name in STAND_INS:
            yield name, None
        for name in self.options.users:
            yield name, users._default_manager.get_by_natural_key(name)

    def check_the_way_in(self, visitor, urlconf):
        response = visitor.get(self.address)
        if response is None or response.status_code != 200:
            answer = visitor.look(self.address)
            sys.exit(
                f"  A superuser gets {answer} instead of the home page. If that's an "
                "error, it's the project's or Backroom's. If a second step guards the "
                "log-in, turn it off in settings of your own for this, and test it by "
                "hand."
            )

    def check_whose(self, answers):
        """Whether these are Backroom's, or this would compare Django with Django."""
        opened = [one for one in answers if one["answer"].get("status") == 200]
        if opened and all(one["is_djangos"] for one in opened):
            sys.exit(
                "  Not one page came from Backroom, so there's nothing to compare. "
                "Something in the project\n  picks the addresses by itself, such as "
                "middleware."
            )

    def addresses(self, visitor):
        """What to look at, with whether it's one that lists filter or sort by."""
        yield self.address, "index"
        for model in self.models:
            meta = model._meta
            start = f"{self.address}{meta.app_label}/{meta.model_name}/"
            yield start, f"{meta.label} list"
            yield f"{start}add/", f"{meta.label} form"
            yield f"{start}999999999/change/", f"{meta.label} missing"
            found = getattr(visitor.get(start), "context_data", None) or {}
            changelist = found.get("cl")
            keys = self.keys(model, changelist)
            if not keys:
                self.empty.append(meta.label)
            for key in keys:
                yield f"{start}{key}/change/", f"{meta.label} form"
                yield f"{start}{key}/delete/", f"{meta.label} delete"
                yield f"{start}{key}/history/", f"{meta.label} history"
            if changelist:
                for query in queries(changelist):
                    yield start + query, f"{meta.label} list"

    def keys(self, model, changelist):
        from django.contrib.admin.utils import quote
        from django.db import DatabaseError

        if changelist:
            rows = list(changelist.result_list[:OBJECTS])
        elif hasattr(model, "_base_manager"):
            try:
                with undone():
                    rows = list(model._base_manager.all()[:OBJECTS])
            except DatabaseError:  # Its list has failed too, and is in the report.
                rows = []
        else:  # Such as the settings of django-constance.
            rows = []
        name = changelist.pk_attname if changelist else "pk"
        return [quote(getattr(row, name)) for row in rows]

    def compare(self, who, addresses, django, backroom):
        for (url, page), old, new in zip(addresses, django, backroom):
            if old["answer"] != new["answer"]:
                self.different.append((who, url, old["answer"], new["answer"]))
                continue
            self.same += 1
            if new["answer"].get("status", 500) >= 500:
                self.broken.append((who, url, new["answer"]))
            if new["is_djangos"]:
                self.left.setdefault(page, url)

    def save_unchanged(self, user, addresses):
        forms = [url for url, page in addresses if url.endswith("/change/")]
        forms = [url for url in forms if "/999999999/" not in url]
        for url in forms:
            results = []
            for urlconf in self.urlconfs:
                with answering(urlconf):
                    results.append(Visitor(user).save(url, self.site))
            who = "superuser, saving it unchanged"
            if results[0] == results[1]:
                self.same += 1
            else:
                self.different.append((who, url, *results))

    def report(self):
        total = self.same + len(self.different)
        print(f"  The same answer: {self.same} of {total}")
        print(
            "  It compares statuses, rows, counts and actions. It can't see boxes whose "
            "script fails, filters that\n  offer less, missing buttons or secrets in the "
            "history. For those, see parts 2 to 4 of jobs/check.md.\n"
            "  At least try by hand: drag a row wherever people reorder, add and remove "
            "a value in every box\n  that isn't a plain one, and leave a list and a form "
            "open for a minute, then read the server's log."
        )
        for found in grouped(self.different, lambda one: differences(*one[2:])):
            who, url, old, new = found[0]
            print(f"  DIFFERENT for {who}: {url}{more(found)}")
            for line in differences(old, new):
                print(f"    {line}")
        for found in grouped(self.broken, lambda one: one[2].get("error")):
            who, url, answer = found[0]
            error = answer.get("error", "")
            print(f"  An error in both, for {who}: {url}{more(found)} {error}")
        if self.empty:
            print(f"  No rows, so no forms were opened: {', '.join(self.empty)}")
        for page, url in self.left.items():
            print(f"  Still Django's page: {page}, such as {url}")
        return not self.different


def differences(old, new):
    lines = []
    for name in sorted({*old, *new}, key=str):
        if old.get(name) != new.get(name):
            django, backroom = old.get(name), new.get(name)
            if isinstance(django, list) and isinstance(backroom, list):
                only = [one for one in django if one not in backroom]
                others = [one for one in backroom if one not in django]
                if only or others:  # And not just in another order.
                    lines.append(f"{name}, only in Django's: {short(only)}")
                    lines.append(f"{name}, only in Backroom's: {short(others)}")
                    continue
            lines.append(f"{name}: Django {short(django)}")
            lines.append(f"{name}: Backroom {short(backroom)}")
    return lines


def grouped(found, cause):
    """One fault can show on hundreds of pages. Those are together, the first in front."""
    groups = {}
    for one in found:
        groups.setdefault(re.sub(r"\d+", "0", str(cause(one))), []).append(one)
    return list(groups.values())


def more(found):
    if not found[1:]:
        return ""
    others = [
        who for who in dict.fromkeys(one[0] for one in found) if who != found[0][0]
    ]
    also = f", also for {', '.join(others)}" if others else ""
    return f" and {len(found) - 1} more with the same answer{also}"


def short(value):
    text = repr(value)
    return text if len(text) < 200 else f"{text[:200]}…"


def stand_in(superuser, actions):
    """The superuser, with these permissions instead. For as long as undone() lasts."""
    from django.contrib.auth.models import Permission
    from django.core.exceptions import FieldDoesNotExist

    users = type(superuser)
    try:
        users._meta.get_field("is_superuser")
        users._meta.get_field("user_permissions")
        users._meta.get_field("groups")
    except FieldDoesNotExist:
        return None
    users._base_manager.filter(pk=superuser.pk).update(is_superuser=False)
    user = users._base_manager.get(pk=superuser.pk)
    user.groups.clear()
    allowed = [
        permission
        for permission in Permission.objects.all()
        if permission.codename.partition("_")[0] in actions
    ]
    user.user_permissions.set(allowed)
    return users._base_manager.get(pk=superuser.pk)


def queries(changelist):
    """Filters, sort orders and a search to try on a list."""
    for spec in changelist.filter_specs:
        for choice in list(spec.choices(changelist))[:CHOICES]:
            if choice.get("query_string"):
                yield choice["query_string"]
    for number in range(1, len(changelist.list_display)):
        yield f"?o={number}"
        yield f"?o=-{number}"
    if changelist.search_fields and changelist.result_list:
        words = re.findall(r"\w{3,}", str(changelist.result_list[0]))
        yield f"?q={(words or ['a'])[0]}"


class Visitor:
    def __init__(self, user):
        from django.conf import settings
        from django.contrib.auth import load_backend
        from django.test import Client

        self.client = Client()
        # Some only know about permissions, and can't say who's logged in.
        backend = next(
            path
            for path in settings.AUTHENTICATION_BACKENDS
            if hasattr(load_backend(path), "get_user")
        )
        self.client.force_login(user, backend=backend)
        self.error = None

    def get(self, url, data=None):
        self.error = None
        with undone(), scoped():
            try:
                if data is None:
                    return self.client.get(url, secure=True)
                return self.client.post(url, data, secure=True)
            except Exception as error:  # The project's own code can raise anything.
                self.error = f"{type(error).__name__}: {error}"
                return None

    def look(self, url):
        response = self.get(url)
        if response is None:
            return {"answer": {"error": self.error}, "is_djangos": False}
        answer = {"status": response.status_code}
        if response.has_header("Location"):
            answer["leads to"] = response["Location"]
        changelist = (getattr(response, "context_data", None) or {}).get("cl")
        if response.status_code == 200 and changelist:
            admin = changelist.model_admin
            answer["rows"] = [str(row.pk) for row in changelist.result_list]
            answer["count"] = changelist.result_count
            answer["actions"] = sorted(admin.get_actions(response.wsgi_request))
        is_page = response.status_code == 200 and not response.has_header("X-Backroom")
        return {"answer": answer, "is_djangos": is_page}

    def save(self, url, site):
        """Which stored values change when a form is saved as it is."""
        response = self.get(url)
        if response is None or response.status_code != 200:
            return {"form": "doesn't open"}
        reader = FormReader()
        reader.feed(response.content.decode(response.charset))
        data = {**reader.largest(), "_continue": "1"}
        model, key = object_at(url, site)
        before = stored(model, key)
        with undone():
            try:
                with scoped():
                    response = self.client.post(url, data, secure=True)
            except Exception as error:  # As above.
                return {"error": f"{type(error).__name__}: {error}"}
            if response.status_code != 302:
                return {"saved": False}
            after = stored(model, key)
        changed = {
            name for name in {*before, *after} if before.get(name) != after.get(name)
        }
        return {"saved": True, "changed": sorted(changed)}


def object_at(url, site):
    from django.contrib.admin.utils import unquote

    app, name, key = url.split("/")[-5:-2]
    meta = {(m._meta.app_label, m._meta.model_name): m for m in site._registry}
    return meta[app, name], unquote(key)


def stored(model, key):
    """Everything stored about an object and the rows that point to it."""
    values = {}
    try:
        found = model._base_manager.filter(pk=key)
        add_rows(values, model._meta.label, found)
        for field in model._meta.many_to_many:
            if not hasattr(field, "m2m_field_name"):  # The tags of django-taggit.
                tags = [tag for obj in found for tag in field.value_from_object(obj)]
                values[field.name] = sorted(map(str, tags))
                continue
            rows = field.remote_field.through._base_manager.filter(
                **{field.m2m_field_name(): key}
            )
            others = rows.values_list(field.m2m_reverse_field_name(), flat=True)
            values[field.name] = sorted(map(str, others))
        for relation in model._meta.related_objects:
            if relation.one_to_many or relation.one_to_one:
                rows = relation.related_model._base_manager.filter(
                    **{f"{relation.field.name}__in": found}
                )
                add_rows(values, relation.related_model._meta.label, rows[:1000])
    except (TypeError, ValueError):
        pass  # An address that isn't the primary key. Then only the answer counts.
    return values


def add_rows(values, label, rows):
    for row in rows.values():
        key = next(iter(row.values()))
        for name, value in row.items():
            values[f"{label} {key} {name}"] = str(value)


class FormReader(HTMLParser):
    """Reads what a browser would send for each form of a page."""

    def __init__(self):
        super().__init__()
        self.forms, self.templates = [{}], 0
        self.select = self.option = self.area = None

    def largest(self):
        return max(self.forms, key=len)

    def add(self, name, value):
        if name:
            self.forms[-1].setdefault(name, []).append(value)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "template":
            self.templates += 1
        if self.templates:
            return
        if tag == "form":
            self.forms.append({})
        elif tag == "input" and "disabled" not in attrs:
            kind = attrs.get("type", "text")
            if kind in ("checkbox", "radio"):
                if "checked" in attrs:
                    self.add(attrs.get("name"), attrs.get("value", "on"))
            elif kind not in ("submit", "button", "file", "image", "reset"):
                self.add(attrs.get("name"), attrs.get("value") or "")
        elif tag == "select":
            self.select = {**attrs, "chosen": [], "first": None}
        elif tag == "option" and self.select is not None:
            value = attrs.get("value", "")
            if self.select["first"] is None:
                self.select["first"] = value
            if "selected" in attrs:
                self.select["chosen"].append(value)
        elif tag == "textarea":
            self.area = {**attrs, "text": ""}

    def handle_data(self, data):
        if self.area is not None:
            self.area["text"] += data

    def handle_endtag(self, tag):
        if tag == "template":
            self.templates -= 1
        if self.templates:
            return
        if tag == "form":
            self.forms.append({})
        elif tag == "select" and self.select is not None:
            chosen, first = self.select["chosen"], self.select["first"]
            if not chosen and first is not None and "multiple" not in self.select:
                chosen = [first]
            if "disabled" not in self.select:
                for value in chosen:
                    self.add(self.select.get("name"), value)
            self.select = None
        elif tag == "textarea" and self.area is not None:
            text = self.area["text"]
            text = text[1:] if text.startswith("\n") else text
            if "disabled" not in self.area:
                self.add(self.area.get("name"), text)
            self.area = None


if __name__ == "__main__":
    main()
