"""
Opens an admin form, sends it back as a browser would, and compares what the database
holds before and after. For any project with both admins:

    class ShopRoundTrips(RoundTripMixin, TestCase):
        def test_products(self):
            for product in Product.objects.all():
                self.assert_untouched(product)
                self.assert_saves(product, {"name": "Tea"}, {"name": "Tea"})

Every table of every installed app is compared, so a row that's lost, added or moved shows
up wherever it is. ``assert_untouched()`` and ``assert_saves()`` do the same in Django's own
admin, and it has to leave the same behind. ``django=DIFFERENT`` names what Django's gets
wrong and Backroom doesn't, and fails once that isn't true any more.
"""

import calendar
import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urlencode

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.utils import quote
from django.db import models, transaction
from django.http import QueryDict

BACKROOM, DJANGO = "/admin/", "/django-admin/"

# What Django's admin does with the same edit.
SAME, DIFFERENT, NOT_TRIED = "same", "different", "not tried"

# Written by the admin itself, whatever is saved.
IGNORED = {"admin.LogEntry", "sessions.Session"}


# What a browser sends


class Forms(HTMLParser):
    """The values of each form on a page, by the rules of the HTML standard."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.forms = []  # [{"entries": [(name, value)], "buttons": [...]}]
        self.stack = []  # What's around: "template", "fieldset off"
        self.form = self.area = self.select = self.option = None
        self.feed(html)
        self.close()

    @property
    def is_off(self):
        return bool(self.stack)

    def add(self, name, value):
        if name and self.form is not None and not self.is_off:
            self.form["entries"].append((name, value))

    def handle_starttag(self, tag, attrs):
        attrs = {name: "" if value is None else value for name, value in attrs}
        is_disabled = "disabled" in attrs
        if tag == "form":
            self.form = {"method": attrs.get("method", "get").lower(), "entries": []}
            self.form["buttons"] = []
            self.forms.append(self.form)
        elif (
            tag == "template"
            or (tag == "fieldset" and is_disabled)
            or (self.stack and tag == self.stack[-1])
        ):
            self.stack.append(tag)
        elif tag == "textarea":
            self.area = {"name": attrs.get("name"), "text": "", "off": is_disabled}
        elif tag == "select":
            self.select = {"name": attrs.get("name"), "off": is_disabled, "options": []}
            self.select["many"] = "multiple" in attrs
            self.select["rows"] = rows_shown(attrs.get("size", ""))
            self.select["group off"] = False
        elif tag == "optgroup" and self.select is not None:
            self.end_option()
            self.select["group off"] = is_disabled
        elif tag == "option" and self.select is not None:
            self.end_option()
            is_off = is_disabled or self.select["group off"]
            self.option = {"value": attrs.get("value"), "text": "", "off": is_off}
            self.option["chosen"] = "selected" in attrs
        elif tag == "input" and not is_disabled:
            self.handle_input(attrs)
        elif tag == "button" and self.form is not None and attrs.get("name"):
            self.form["buttons"].append((attrs["name"], attrs.get("value", "")))

    def handle_input(self, attrs):
        kind, name = attrs.get("type", "text").lower(), attrs.get("name")
        value = attrs.get("value", "")
        if kind in ("submit", "image"):
            if self.form is not None:
                self.form["buttons"].append((name, value))
        elif kind in ("checkbox", "radio"):
            if "checked" in attrs:
                self.add(name, attrs.get("value", "on"))
        elif kind not in ("button", "reset", "file"):
            self.add(name, shown(kind, value))

    def handle_data(self, data):
        if self.area is not None:
            self.area["text"] += data
        elif self.option is not None:
            self.option["text"] += data

    def end_option(self):
        if self.option is not None:
            option, self.option = self.option, None
            if option["value"] is None:
                option["value"] = " ".join(option["text"].split())
            self.select["options"].append(option)

    def handle_endtag(self, tag):
        if self.stack and tag == self.stack[-1]:
            self.stack.pop()
        elif tag == "form":
            self.form = None
        elif tag == "textarea" and self.area is not None:
            area, self.area = self.area, None
            # One line break after the tag isn't part of the text.
            text = re.sub(r"\r\n?", "\n", area["text"])
            text = text[1:] if text.startswith("\n") else text
            if not area["off"]:
                self.add(area["name"], text.replace("\n", "\r\n"))
        elif tag == "option" and self.select is not None:
            self.end_option()
        elif tag == "optgroup" and self.select is not None:
            self.end_option()
            self.select["group off"] = False
        elif tag == "select" and self.select is not None:
            self.end_option()
            select, self.select = self.select, None
            chosen = [o for o in select["options"] if o["chosen"]]
            if not select["many"]:
                chosen = chosen[-1:]
                # A closed one always shows an option. A list may have none chosen.
                if not chosen and select["rows"] == 1:
                    chosen = [o for o in select["options"] if not o["off"]][:1]
            for option in chosen:
                if not option["off"] and not select["off"]:
                    self.add(select["name"], option["value"])


def rows_shown(size):
    """How many rows a select has that isn't ``multiple``."""
    number = re.match(r"\s*\+?(\d+)", size)
    return int(number[1]) or 1 if number else 1


NUMBER = r"-?(\d+(\.\d+)?|\.\d+)([eE][-+]?\d+)?"
DATE = r"\d{4,}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])"
TIME = r"([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d{1,3})?)?"
# What a box of this kind can hold. Anything else leaves it empty.
KINDS = {
    "number": NUMBER,
    "range": NUMBER,
    "date": DATE,
    "time": TIME,
    "datetime-local": f"{DATE}[T ]{TIME}",
}


def is_real_day(value):
    """Whether a value that starts with a date names a day that exists, in any year."""
    year, month, day = map(int, re.match(r"(\d+)-(\d+)-(\d+)", value).groups())
    # The calendar repeats after 400 years, and Python's stops at 9999.
    return year > 0 and day <= calendar.monthrange(2000 + year % 400, month)[1]


def shortest(value):
    """A date with a time, as a browser writes it: no seconds if they're zero."""
    date, time = re.split("[T ]", value)
    year, rest = date.split("-", 1)
    if "." in time:
        time = time.rstrip("0").rstrip(".")
    if re.fullmatch(r"\d+:\d+:00", time):
        time = time[:-3]
    return f"{int(year):04}-{rest}T{time}"


def shown(kind, value):
    """The value of a box, once the browser has read the one in the page."""
    if kind == "hidden":
        return re.sub(r"\r\n|\r|\n", "\r\n", value)
    if kind != "number":  # There, a blank or a line break leaves the box empty.
        value = re.sub(r"[\r\n]", "", value)
        if kind in ("email", "url", *KINDS):
            value = value.strip()
    if kind in KINDS and not re.fullmatch(KINDS[kind], value):
        return ""
    if kind in ("date", "datetime-local") and not is_real_day(value):
        return ""
    return shortest(value) if kind == "datetime-local" else value


def filled_in(response, holding=None):
    """
    The values of the page's form as ``{name: [values]}``. ``holding`` is the name of a
    field that tells which form is meant, if it isn't the longest one.
    """
    page = Forms(response.content.decode(response.charset))
    found = [form for form in page.forms if form["method"] == "post"]
    if holding:
        found = [f for f in found if any(name == holding for name, _v in f["entries"])]
    if not found:
        raise AssertionError("There's no form on this page.")
    form = max(found, key=lambda form: len(form["entries"]))
    values = {}
    for name, value in form["entries"]:
        values.setdefault(name, []).append(value)
    return values


def with_changes(values, changes):
    """``None`` leaves a name out, as for a box that isn't ticked any more."""
    values = dict(values)
    for name, value in (changes or {}).items():
        if value is None:
            values.pop(name, None)
        else:
            is_list = isinstance(value, (list, tuple))
            values[name] = [str(v) for v in value] if is_list else [value]
    return values


# What the database holds


def stored_file(value):
    """A file by its name and what's in it."""
    if not value:
        return str(value or "")
    if not value.storage.exists(value.name):
        return f"{value.name} (missing)"
    with value.storage.open(value.name) as file:
        return f"{value.name} {hashlib.sha256(file.read()).hexdigest()[:12]}"


def comparable(field, obj):
    value = getattr(obj, field.attname)
    if isinstance(field, models.FileField):
        return stored_file(value)
    if isinstance(value, memoryview):
        return bytes(value)
    if hasattr(value, "hexewkb"):
        return value.hexewkb.decode()
    if hasattr(value, "amount") and hasattr(value, "currency"):
        return value.amount
    # 1 == 1.0 == True, and an empty list isn't None.
    return type(value).__name__, value


def mismatch(wanted, value, place=""):
    """
    The first place where two values from JSON differ, in words. ``""`` if there's none.
    In a list or a dictionary too, 1, 1.0 and True aren't the same.
    """
    inside = None
    if isinstance(wanted, dict) and isinstance(value, dict):
        if wanted.keys() == value.keys():
            inside = [(key, wanted[key], value[key]) for key in wanted]
    elif isinstance(wanted, list) and isinstance(value, list):
        if len(wanted) == len(value):
            inside = zip(range(len(value)), wanted, value)
    elif type(wanted) is type(value) and wanted == value:
        inside = []
    if inside is None:
        kinds = type(wanted).__name__, type(value).__name__
        return f"{place}: expected {wanted!r} ({kinds[0]}), got {value!r} ({kinds[1]})"
    found = (mismatch(one, other, f"{place}[{key!r}]") for key, one, other in inside)
    return next(filter(None, found), "")


def is_same(old, new):
    """For two values from ``comparable()``."""
    if isinstance(old, tuple) and isinstance(old[1], (dict, list)):
        return old[0] == new[0] and not mismatch(old[1], new[1])
    return old == new


def holds_json(key):
    """If a key of ``differences()`` names a field with JSON, of Django or a package."""
    label, *_key, name = key.split(" ")
    return any(
        kind.__name__ == "JSONField"
        for field in apps.get_model(label)._meta.concrete_fields
        if field.attname == name
        for kind in type(field).__mro__
    )


def tables(ignore=()):
    """``{"shop.Tag": {key: {"name": value}}}`` for every table."""
    found = {}
    for model in apps.get_models(include_auto_created=True):
        opts = model._meta
        if opts.label in {*IGNORED, *ignore} or opts.proxy or not opts.managed:
            continue
        fields = opts.local_concrete_fields
        rows = models.QuerySet(model).order_by("pk")
        found[opts.label] = {
            row.pk: {f.attname: comparable(f, row) for f in fields} for row in rows
        }
    return found


def differences(before, after):
    """``{"shop.Tag 3 name": (old, new)}``, and "added" or "deleted" for whole rows."""
    found = {}
    for label, old in before.items():
        new = after[label]
        for key in new.keys() - old.keys():
            found[f"{label} {key}"] = "added"
        for key in old.keys() - new.keys():
            found[f"{label} {key}"] = "deleted"
        for key in old.keys() & new.keys():
            for name, value in old[key].items():
                if not is_same(value, new[key][name]):
                    found[f"{label} {key} {name}"] = (value, new[key][name])
    return found


class Refused(AssertionError):
    """The form came back with mistakes."""

    def __init__(self, response):
        self.response = response
        super().__init__(f"{response.status_code}: {mistakes(response)}")


def mistakes(response):
    context = getattr(response, "context", None) or {}
    found = []
    for name in ("form", "adminform"):
        form = context.get(name) if hasattr(context, "get") else None
        form = getattr(form, "form", form)
        if getattr(form, "errors", None):
            found.append(form.errors.get_json_data())
            break
    text = response.content.decode(response.charset)
    for one in re.findall(r'(?s)<ul class="errorlist[^>]*>.*?</ul>', text)[:6]:
        found.append(re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", one)).strip())
    return found or "no mistakes named"


class RoundTripMixin:
    """For a ``TestCase`` whose user is signed in, with both admins at these addresses."""

    backroom, django = BACKROOM, DJANGO
    # Labels of tables that saving is meant to write to, such as "library.HistoricalBook".
    ignored_tables = ()
    # ``{"shop.Order": {"modified"}}`` for what changes by itself with each save.
    touched_by_saving = {}
    # Boxes for times have whole seconds, in Django's admin too. True for sample data that
    # was made with ``timezone.now()``.
    forgives_microseconds = False

    def address(self, site, obj, page="change"):
        opts = obj._meta
        if page in ("add", "changelist"):
            end = "add/" if page == "add" else ""
            return f"{site}{opts.app_label}/{opts.model_name}/{end}"
        return f"{site}{opts.app_label}/{opts.model_name}/{quote(obj.pk)}/{page}/"

    def open_form(self, url, query=None):
        response = self.client.get(url + (f"?{urlencode(query)}" if query else ""))
        if response.status_code != 200:
            raise AssertionError(f"{url}: {response.status_code}")
        return filled_in(response)

    def send(self, url, values, button="_continue", files=None):
        data = QueryDict(mutable=True)
        for name, sent in values.items():
            data.setlist(name, sent)
        if button:
            data[button] = "1"
        if files is None:
            response = self.client.post(
                url, data.urlencode(), content_type="application/x-www-form-urlencoded"
            )
        else:
            sent = {name: data.getlist(name) for name in data}
            response = self.client.post(url, {**sent, **files})
        if response.status_code != 302:
            raise Refused(response)
        return response

    def save(self, obj, changes=None, site=None, files=None, button="_continue"):
        """Open the form of an object, change some of its boxes and save it."""
        site = site or self.backroom
        page = "changelist" if button == "list" else "change"
        url = self.address(site, obj, page)
        values = with_changes(self.open_form(url), changes)
        return self.send(url, values, "_save" if button == "list" else button, files)

    def effect_of(self, act):
        """What an action changes in the database. All of it is taken back."""
        before = tables(self.ignored_tables)
        with transaction.atomic():
            act()
            found = differences(before, tables(self.ignored_tables))
            transaction.set_rollback(True)
        return self.without_meant(found)

    def without_meant(self, found):
        """Leaves out what saving does on purpose."""
        left = {}
        for key, change in found.items():
            label, *_key, name = key.split(" ")
            if name in self.touched_by_saving.get(label, ()):
                continue
            if self.forgives_microseconds and isinstance(change, tuple):
                old, new = (
                    value[1] if isinstance(value, tuple) else value for value in change
                )
                if hasattr(old, "microsecond") and old.replace(microsecond=0) == new:
                    continue
            left[key] = change
        return left

    def outcome(self, site, obj, changes=None, **options):
        """What an edit changes in the database, or a text if the form refused it."""
        try:
            return self.effect_of(lambda: self.save(obj, changes, site, **options))
        except Refused as error:
            return f"refused {error}"

    def assert_untouched(self, obj, django=SAME, **options):
        """Saving without changing anything leaves every table as it was."""
        self.assert_saves(obj, None, {}, django, **options)

    def assert_saves(self, obj, changes, expected, django=SAME, **options):
        """
        Saving with these boxes changed stores exactly this in the object's own row, and
        touches nothing else. A key with a space in it names another row, as
        ``differences()`` does.
        """
        label = obj._meta.concrete_model._meta.label
        wanted = {
            key if " " in key else f"{label} {obj.pk} {key}": value
            for key, value in expected.items()
        }
        ours = self.outcome(self.backroom, obj, changes, **options)
        self.assert_stored(ours, wanted, f"Backroom, {obj!r}")
        if django == NOT_TRIED:
            return
        theirs = self.outcome(self.django, obj, changes, **options)
        if django == SAME:
            self.assert_stored(theirs, wanted, f"Django, {obj!r}")
        elif not self.json_mismatches(theirs, wanted):
            self.assertNotEqual(
                self.new_values(theirs), wanted, f"Django is right now, {obj!r}"
            )

    def assert_stored(self, found, wanted, who):
        wrong = self.json_mismatches(found, wanted)
        message = "\n".join([who, *wrong])
        self.assertEqual(self.new_values(found), wanted, message)
        if wrong:  # Equal to Python, but not in JSON.
            self.fail(message)

    def assert_all_untouched(self, each=3, django=SAME, leave_out=()):
        """
        The first objects of every model that this user may change, and each list that can
        be edited.
        Returns the names of the models, to check that none was forgotten.
        """
        request = self.client.get(self.backroom).wsgi_request
        tried = []
        for model, model_admin in admin.site._registry.items():
            label = model._meta.label
            first = model._default_manager.order_by("pk")[:each]
            objects = [
                o for o in first if model_admin.has_change_permission(request, o)
            ]
            if label in leave_out or not objects:
                continue
            for obj in objects:
                with self.subTest(model=label, key=obj.pk):
                    self.assert_untouched(obj, django=django)
            if model_admin.list_editable:
                with self.subTest(model=label, list=True):
                    self.assert_untouched(objects[0], django=django, button="list")
            tried.append(label)
        return tried

    def assert_refused(self, obj, changes=None, django=SAME, **options):
        """The form comes back with a mistake, and nothing is stored."""
        ours = self.outcome(self.backroom, obj, changes, **options)
        self.assertIsInstance(ours, str, f"Backroom saved {obj!r}: {ours}")
        if django == SAME:
            theirs = self.outcome(self.django, obj, changes, **options)
            self.assertIsInstance(theirs, str, f"Django saved {obj!r}: {theirs}")

    @staticmethod
    def json_mismatches(found, wanted):
        """What's wrong with the JSON among the changes, in words. A list."""
        wrong = []
        for key, change in () if isinstance(found, str) else found.items():
            if isinstance(change, tuple) and holds_json(key):
                (_kind, old), (_kind, new) = change
                # What isn't expected to change should be as it was.
                text = mismatch(wanted.get(key, old), new)
                if text:
                    wrong.append(key + text)
        return wrong

    @staticmethod
    def new_values(found):
        if isinstance(found, str):
            return found
        plain = {}
        for key, change in found.items():
            new = change[1] if isinstance(change, tuple) else change
            plain[key] = new[1] if isinstance(new, tuple) else new
        return plain
