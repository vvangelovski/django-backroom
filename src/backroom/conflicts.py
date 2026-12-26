"""
Notice when someone else saved an object while its form was open.

The form carries a short digest of each value as it was when the page was made.
If a stored value is different by the time the form comes back, it stays, unless the
user changed the same field. Then they are asked first.
"""

import json
import re
from datetime import datetime, time, timezone
from html.parser import HTMLParser
from time import time as clock

from django import forms
from django.core.validators import EMPTY_VALUES
from django.utils.crypto import constant_time_compare
from django.utils.timezone import is_aware

from . import changes, compat, older, packages

# Names the hidden input. An underscore, like Django's own, to avoid field names.
FIELD = "_opened"


def digest(user, model, key, name, value):
    """
    Says whether a value is still the same, and nothing else. It differs for each
    user, object and field, so nobody can store a guess somewhere and compare.
    """
    text = json.dumps(
        [str(user.pk), model._meta.label, str(key), name, value], default=str
    )
    return older.digest("backroom.conflicts", text)[:16]


def as_sent(field, obj):
    """
    A stored value as text. A form can't send everything back just as it's stored. What
    it leaves off mustn't look like a change: parts of a second, the time zone, blanks
    around text, the kind of line breaks.
    """
    value = field.value_from_object(obj)
    # Not every field can write out a missing value, such as ArrayField.
    if value in EMPTY_VALUES:
        return ""
    if isinstance(value, datetime) and is_aware(value):
        value = value.astimezone(timezone.utc)
    if isinstance(value, (datetime, time)):
        return value.isoformat(timespec="seconds")
    text = str(field.value_to_string(obj))
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def stored(obj, names):
    """``{name: text}`` for the stored values of these fields, as a form sends them."""
    values = {}
    for field in obj._meta.many_to_many:
        if field.name in names:
            keys = sorted(str(related.pk) for related in getattr(obj, field.name).all())
            values[field.name] = ",".join(keys)
    for field in obj._meta.concrete_fields:
        if field.name in names:
            values[field.name] = as_sent(field, obj)
    return values


def fingerprint(user, obj, names):
    """
    One digest for an object in a list, and when it was made. That's for changes
    these fields don't tell about, such as to the lines of an order.
    """
    names = set(names) - obj.get_deferred_fields()
    concrete = {field.name for field in obj._meta.concrete_fields}
    values = stored(obj, names & concrete)
    return f"{digest(user, type(obj), obj.pk, '', values)}.{int(clock() * 1000)}"


def is_outdated(seen, user, obj, names):
    """Whether an object changed since ``fingerprint()`` was made."""
    seen, _dot, moment = seen.partition(".")
    now = fingerprint(user, obj, names).partition(".")[0]
    if not constant_time_compare(seen, now) or not moment.isdecimal():
        return True
    return compat.was_changed_after(obj, int(moment[:15]) / 1000)


def digests(user, obj, key, names):
    names = {name for name in names if is_compared(type(obj), name)}
    return {
        name: digest(user, type(obj), key, name, value)
        for name, value in stored(obj, names).items()
    }


def fields_of(user, form, admin):
    """A digest for each field of a row that's edited in the list."""
    names = open_fields(form.fields, [form], admin)
    form.stored_key = form.instance.pk
    return digests(user, form.instance, form.stored_key, names)


def open_fields(base_fields, all_forms, admin):
    """
    Names of the fields whose values the user may see. A form's ``__init__()`` can
    make a field secret, so this looks at the forms and not only at their class.

    A secret counts if the form shows it, as with an API token in an ordinary box.
    Otherwise a form that was open for a while would put back the old one. Without seeing
    it, someone could find out here whether a guess is right.
    """
    return {
        name
        for name, field in base_fields.items()
        if not any(
            changes.is_secret(name, form.fields.get(name, field), admin)
            and not shows_secret(form, name)
            for form in all_forms
        )
    }


PROBE = "backroom-probe"


def shows_secret(form, name):
    """Whether the stored value of a secret can be read in the form."""
    # Validation puts what was sent on the object, so only the first answer counts.
    known = vars(form).setdefault("shown_secrets", {})
    if name not in known:
        known[name] = name in form.fields and is_readable(form, name)
    return known[name]


def is_readable(form, name):
    field = form.fields[name]
    widget = getattr(field.widget, "widget", field.widget)
    if isinstance(field, forms.ModelChoiceField):
        # What it leads to may be secret, but its number isn't.
        return type(widget).__module__.startswith(("django.", "backroom."))
    try:
        if PROBE not in widget.render(name, PROBE):
            return False
        # The form may start with something else than what's stored, such as "****".
        return form.instance.pk is None or form.get_initial_for_field(
            field, name
        ) == form.instance._meta.get_field(name).value_from_object(form.instance)
    except Exception:
        # Not a box for text, or not a field of the model.
        return False


def snapshot(user, form, formsets, admin):
    """
    Digests of what the database holds now: ``{field: digest}``, and for the rows of
    an inline ``{"lines-": {key: digests}}``. Call it before a form is validated,
    because that puts the submitted values on the object.
    """
    names = open_fields(form.base_fields, [form], admin)
    form.stored_key = form.instance.pk
    found = digests(user, form.instance, form.stored_key, names)
    form.from_elsewhere = {}
    for name in from_elsewhere(form, names):
        value = form.get_initial_for_field(form.fields[name], name)
        if is_looked_up(form, name):
            value = drawn(form, name, value)
        if (text := as_entered(form.fields[name], value)) is not None:
            form.from_elsewhere[name] = value
            found[name] = digest(user, type(form.instance), form.stored_key, name, text)
    if packages.tree_fields(form):
        found[TREE] = [place_digest(user, form)]
    for formset in formsets:
        found[f"{formset.prefix}-"] = snapshot_rows(user, formset)
    return found


# Values that aren't in the object's own row, such as a translated text or the members of
# a group. Only the form knows where they are: it starts with them, and saves them.


def from_elsewhere(form, names):
    """Names of those in this form."""
    places = packages.tree_fields(form)
    return [
        name
        for name in names
        if name in form.fields
        and name not in places
        and not form.fields[name].disabled
        and not isinstance(form.fields[name], forms.FileField)
        and not is_compared(type(form.instance), name)
        # Without either, it starts the same for every object, whatever is stored.
        and (
            name in form.initial
            or form.fields[name].initial is not form.base_fields[name].initial
        )
    ]


class Drawn(dict):
    """``{name: [values]}`` for a box, as a browser would send it untouched."""

    def __str__(self):
        return ", ".join(one for values in self.values() for one in values if one)


class Boxes(HTMLParser):
    """Reads those from HTML."""

    def __init__(self):
        super().__init__()
        self.found = Drawn()
        self.area = self.select = None

    def add(self, name, value):
        if name:
            self.found.setdefault(name, []).append(value or "")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "textarea":
            self.area = [attrs.get("name"), ""]
        elif tag == "select":
            self.select = attrs.get("name")
        elif tag == "option" and "selected" in attrs:
            self.add(self.select, attrs.get("value"))
        elif tag == "input":
            can_be_off = attrs.get("type") in ("checkbox", "radio")
            if not can_be_off or "checked" in attrs:
                self.add(attrs.get("name"), attrs.get("value"))

    def handle_data(self, data):
        if self.area:
            self.area[1] += data

    def handle_endtag(self, tag):
        if tag == "textarea" and self.area:
            # A browser leaves off the first line break, which Django puts there.
            name, text = self.area
            self.add(name, text[1:] if text.startswith("\n") else text)
            self.area = None


def is_looked_up(form, name):
    """
    Whether the form starts with a key, and its box looks up the text that belongs to it.
    Then only the box can say what the text is.
    """
    model = type(form.instance)
    return has_field(model, name) and not isinstance(
        form.fields[name], (forms.ModelChoiceField, forms.ModelMultipleChoiceField)
    )


def drawn(form, name, value):
    boxes = Boxes()
    boxes.feed(str(form.fields[name].widget.render(form.add_prefix(name), value, {})))
    boxes.close()
    return boxes.found


def as_entered(field, value):
    """
    A value a form starts with, or one that it has checked, as text that's the same for
    both. None if there's no telling.
    """
    if isinstance(value, Drawn):
        tidy = {
            name: [one.replace("\r\n", "\n").strip() for one in values]
            for name, values in value.items()
        }
        return json.dumps(tidy, sort_keys=True)
    if callable(value) and not hasattr(value, "all"):
        return None  # Such as the time it is now.
    if isinstance(field, forms.BooleanField) and not isinstance(
        field, forms.NullBooleanField
    ):
        return str(bool(value))
    if hasattr(value, "all"):
        value = list(value.all())
    if isinstance(field, forms.ModelChoiceField):
        value = field.prepare_value(value)
    if value in EMPTY_VALUES:
        return ""
    if isinstance(value, (list, tuple, set)):
        return json.dumps(sorted(str(getattr(one, "pk", one)) for one in value))
    if isinstance(value, datetime) and is_aware(value):
        value = value.astimezone(timezone.utc)
    if isinstance(value, (datetime, time)):
        return value.isoformat(timespec="seconds")
    if type(value).__str__ is object.__str__:
        return None  # It would say where it is in memory.
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def settle_elsewhere(user, form, opened, current):
    """
    ``settle()`` for those, before the form is validated: some write to the database then.
    So whoever left a field alone gets someone else's value as if they had sent it.
    """
    form.meanwhile, both = [], []
    for name, value in form.from_elsewhere.items():
        now = current[name]
        if opened.get(name, now) == now:
            continue
        sent = sent_elsewhere(user, form, name, form.data)
        if sent == now:
            form.meanwhile.append(name)
        elif sent == opened[name]:
            data = with_value(form, name, value)
            if sent_elsewhere(user, form, name, data) == now:
                form.data = data
                form.meanwhile.append(name)
            else:
                both.append(name)
        elif sent is not None:
            both.append(name)
    return both


def sent_elsewhere(user, form, name, data):
    """A digest of what was sent, or None if the form won't accept it."""
    field = form.fields[name]
    if isinstance(shown := form.from_elsewhere[name], Drawn):
        # A box that's there now but wasn't then doesn't count.
        value = Drawn((key, data.getlist(key)) for key in shown if key in data)
        text = as_entered(field, value)
        return digest(user, type(form.instance), form.stored_key, name, text)
    value = field.widget.value_from_datadict(data, form.files, form.add_prefix(name))
    try:
        text = as_entered(field, field.clean(value))
    except forms.ValidationError:
        return None
    return digest(user, type(form.instance), form.stored_key, name, text)


def as_shown(field, value):
    if hasattr(value, "all"):
        value = list(value.all())
    return field.prepare_value(value)


def as_cleaned(field, value):
    """A value a form starts with, as the form would have it once it's checked."""
    if isinstance(value, Drawn):
        return str(value)
    try:
        return field.clean(as_shown(field, value))
    except (forms.ValidationError, TypeError, ValueError):
        return value


def with_value(form, name, value):
    """What was sent, with another value for this field."""
    data, key, field = form.data.copy(), form.add_prefix(name), form.fields[name]
    if isinstance(value, Drawn):
        for box, values in value.items():
            data.setlist(box, values)
        return data
    value = as_shown(field, value)
    data.pop(key, None)
    if isinstance(value, (list, tuple, set)):
        data.setlist(key, [str(getattr(one, "pk", one)) for one in value])
    elif value is True:
        data[key] = "on"
    elif value not in (None, False):
        shown = field.widget.format_value(value)
        data[key] = shown if isinstance(shown, str) else str(value)
    else:
        data[key] = ""
    return data


# Not a field of the model, so it's in a list to keep it apart from those.
TREE = "_tree"


def place_digest(user, form, is_sent=False):
    place = packages.tree_place(form, is_sent)
    return digest(user, type(form.instance), form.stored_key, TREE, place)


def keep_place(user, form, opened, current):
    """
    Leave a node of a tree where someone else moved it, unless this user moves it too.
    The form says where it was when it was opened, and saving would take it back there.
    """
    before = opened.get(TREE)
    if before == current.get(TREE) or before != [place_digest(user, form, True)]:
        return
    for name in packages.tree_fields(form):
        field = form.fields[name]
        form.cleaned_data[name] = field.clean(field.prepare_value(form.initial[name]))
        if name in form.changed_data:
            form.changed_data.remove(name)


def snapshot_rows(user, formset):
    names = row_fields(formset)
    return {
        str(row.pk): pack(digests(user, row, row.pk, names), names)
        for row in formset.get_queryset()
    }


def row_fields(formset):
    names = open_fields(formset.form.base_fields, formset.forms, formset.inline)
    # What makes it a row of this object can't be changed.
    fixed = {
        formset.model._meta.pk.name,
        getattr(formset, "fk", formset.model._meta.pk).name,
    }
    return sorted(names - fixed)


# An order can have hundreds of lines, so each value of a row gets fewer characters.
SHORT = 8


def pack(values, names):
    return "".join(values[name][:SHORT] for name in names if name in values)


def unpack(text, names, model):
    """The reverse, or nothing if the row had other fields then."""
    names = [name for name in names if is_compared(model, name)]
    if not isinstance(text, str) or len(text) != SHORT * len(names):
        return {}
    return {name: text[i * SHORT : (i + 1) * SHORT] for i, name in enumerate(names)}


def has_field(model, name):
    fields = [*model._meta.concrete_fields, *model._meta.many_to_many]
    return any(field.name == name for field in fields)


def is_compared(model, name):
    """
    Whether the object itself tells what's stored in this field. Some relations put a text
    in another table: they read and write it themselves, and their column stays the same.
    They do that when a form is saved, or as soon as something is assigned to them.
    """
    fields = [*model._meta.concrete_fields, *model._meta.many_to_many]
    field = next((field for field in fields if field.name == name), None)
    if field is None:
        return False
    if not field.is_relation or field.many_to_many:
        return True
    return is_djangos(type(field), "save_form_data") and is_djangos(
        field.forward_related_accessor_class, "__set__"
    )


def is_djangos(cls, name):
    owner = next(base for base in cls.__mro__ if name in vars(base))
    return owner.__module__.startswith("django.")


def read(data, name=FIELD):
    """What the submitted form carried, or None for a form without it."""
    try:
        opened = json.loads(data.get(name, ""))
    except ValueError:
        return None
    return opened if isinstance(opened, dict) else None


def sent_digests(user, form, names):
    """Digests of what was submitted, once the form has been validated."""
    found = digests(user, form.instance, form.stored_key, names)
    for field in form.instance._meta.many_to_many:
        if field.name in names and field.name in form.cleaned_data:
            keys = sorted(str(item.pk) for item in form.cleaned_data[field.name])
            model = type(form.instance)
            found[field.name] = digest(
                user, model, form.stored_key, field.name, ",".join(keys)
            )
    return found


def settle(user, form, opened, current, ordering=None):
    """
    Compare a valid form with what its user saw and with what's stored now. Where
    only someone else changed a field, their value stays. Returns the names of the
    fields that both changed. ``form.meanwhile`` gets the names of the others, which
    includes those where both entered the same.
    """
    # Some are settled already, by settle_elsewhere().
    form.meanwhile = [*getattr(form, "meanwhile", ())]
    elsewhere = getattr(form, "from_elsewhere", {})
    keep_place(user, form, opened, current)
    stale = [
        name
        for name, now in current.items()
        if isinstance(now, str)
        and opened.get(name, now) != now
        and name != ordering
        and name not in elsewhere
    ]
    if not stale:
        return []
    sent = sent_digests(user, form, stale)
    both = []
    theirs = type(form.instance)._base_manager.get(pk=form.stored_key)
    for name in stale:
        now = sent[name][: len(current[name])]
        if now == opened[name]:
            keep(form, name, theirs)
            form.meanwhile.append(name)
        elif now == current[name]:
            form.meanwhile.append(name)
        else:
            both.append(name)
    return both


def keep(form, name, theirs):
    """Save, and show, someone else's value for a field this user didn't touch."""
    field = theirs._meta.get_field(name)
    if field.many_to_many:
        value = form.cleaned_data[name] = list(getattr(theirs, name).all())
    else:
        setattr(form.instance, field.attname, getattr(theirs, field.attname))
        value = field.value_from_object(theirs)
        form.cleaned_data[name] = getattr(form.instance, name)
    if name in form.changed_data:
        form.changed_data.remove(name)
    if name in form.fields:
        form.fields[name].bound_data = lambda data, initial: value


def settle_rows(user, formset, opened, current, ordering=None):
    """
    The same for an inline: ``(form, names)`` for each row that both changed. The
    places of the rows, in the field ``ordering``, only make sense together.
    """
    names = row_fields(formset)
    both = settle_order(user, formset, opened, current, ordering) if ordering else []
    for form in formset.initial_forms:
        key = str(form.instance.pk)
        before = unpack(opened.get(key), names, formset.model)
        now = unpack(current.get(key), names, formset.model)
        if not before or not now or before == now:
            continue
        form.stored_key = form.instance.pk
        if form in formset.deleted_forms:
            both.append((form, [name for name in now if before[name] != now[name]]))
        elif found := settle(user, form, before, now, ordering):
            both.append((form, found))
    return both


def settle_order(user, formset, opened, current, ordering):
    """Whoever moved rows keeps their order. If both did, the user is asked."""
    names = row_fields(formset)
    mine, theirs = [], []
    for form in formset.initial_forms:
        key = str(form.instance.pk)
        before = unpack(opened.get(key), names, formset.model).get(ordering)
        now = unpack(current.get(key), names, formset.model).get(ordering)
        if form in formset.deleted_forms or not before or not now:
            continue
        form.stored_key = form.instance.pk
        if not sent_digests(user, form, [ordering])[ordering].startswith(before):
            mine.append(form)
        if before != now:
            theirs.append(form)
    if mine and theirs:
        return [(form, [ordering]) for form in theirs]
    for form in theirs:
        stored_row = formset.model._base_manager.get(pk=form.stored_key)
        keep(form, ordering, stored_row)
    return []


def is_untouched(user, form, opened, names):
    """Whether a row that's gone was sent just as its user had found it."""
    form.stored_key = form.instance.pk
    before = unpack(opened, names, type(form.instance))
    if not before or not form.is_valid():
        return False
    sent = sent_digests(user, form, names)
    return all(sent[name].startswith(value) for name, value in before.items())


def without_rows(data, prefix, gone):
    """The submitted data of a formset, as if these rows had never been in it."""
    kept = data.copy()
    # Django repeats the first value of some fields under a name with "initial-".
    pattern = re.compile(rf"(initial-)?{re.escape(prefix)}-(\d+)-(.+)", re.DOTALL)
    for key in data:
        if match := pattern.fullmatch(key):
            del kept[key]
    for key in data:
        if (match := pattern.fullmatch(key)) and int(match[2]) not in gone:
            index = int(match[2]) - sum(row < int(match[2]) for row in gone)
            name = f"{match[1] or ''}{prefix}-{index}-{match[3]}"
            kept.setlist(name, data.getlist(key))
    for name in ("TOTAL_FORMS", "INITIAL_FORMS"):
        if count := kept.get(f"{prefix}-{name}"):
            kept[f"{prefix}-{name}"] = str(int(count) - len(gone))
    return kept
