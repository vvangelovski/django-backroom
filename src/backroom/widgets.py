"""
Our replacements for the form widgets Django's admin assigns to fields.

They are swapped in automatically. ``RichTextEditor`` is the exception: ask for
it with ``rich_text_fields = ["description"]`` on a ``ModelAdmin`` or inline.
"""

import copy
import json
import re
import unicodedata
from datetime import datetime

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import CASCADE
from django.forms.utils import to_current_timezone
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.formats import get_format
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext, pgettext_lazy

from . import compat
from .compat import admin_widgets

__all__ = [
    "ArrayInput",
    "AutocompleteSelect",
    "AutocompleteSelectMultiple",
    "DateInput",
    "FileInput",
    "NumberInput",
    "RawIdInput",
    "RawIdListInput",
    "RelatedWidget",
    "RichTextEditor",
    "SplitDateTimeInput",
    "TimeInput",
    "URLInput",
]


# Dates


class NowMixin:
    """Adds a button that fills in today's date or the time now."""

    template_name = "backroom/widgets/now.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # The server's time zone decides what "now" means, not the browser's.
        if settings.USE_TZ:
            now, zone = timezone.localtime(), timezone.get_current_timezone()
        else:
            # What datetime.now() goes by, which Django sets to TIME_ZONE.
            now, zone = datetime.now().astimezone(), settings.TIME_ZONE
        # On the widget, because that's all a widget of several parts passes on.
        context["widget"]["offset"] = int(now.utcoffset().total_seconds())
        context["widget"]["zone"] = zone
        return context


class DateInput(NowMixin, forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        # Browsers only accept ISO values in date inputs, whatever the locale.
        super().__init__(attrs, format="%Y-%m-%d")


class TimeInput(NowMixin, forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%H:%M:%S")


class SplitDateTimeInput(forms.MultiWidget):
    supports_microseconds = False
    template_name = "backroom/widgets/datetime.html"
    use_fieldset = True

    def __init__(self, attrs=None):
        super().__init__(
            [
                DateInput({"aria-label": pgettext_lazy("backroom", "Date")}),
                TimeInput({"aria-label": _("Time")}),
            ],
            attrs,
        )

    def decompress(self, value):
        if value:
            value = to_current_timezone(value)
            return [value.date(), value.time()]
        return [None, None]


# Numbers


class NumberInput(forms.TextInput):
    """
    A text box rather than ``<input type="number">``, which silently drops the
    comma from "12,50" and changes its value when the page is scrolled.
    """

    is_whole = False
    sent = (None, None)

    def format_value(self, value):
        # A form that comes back has what they typed, not how we read it.
        read, typed = self.sent
        return typed if read and value == read else super().format_value(value)

    def value_from_datadict(self, data, files, name):
        typed = super().value_from_datadict(data, files, name)
        if not isinstance(typed, str):
            return typed
        value = self.read(typed)
        self.sent = (value, typed)
        return value

    def read(self, text):
        # A localized field takes out the points that its language groups thousands with,
        # so the decimals have to follow the separator it expects.
        point = get_format("DECIMAL_SEPARATOR") if self.is_localized else "."
        value = self.normalize(text, point)
        if self.is_whole and re.fullmatch(r"-?\d{1,3}\.\d{3}", value):
            if self.is_localized and get_format("DECIMAL_SEPARATOR") == ",":
                # The page itself writes a thousand like this, in German for one.
                return value.replace(".", "")
            # Django reads "10.000" as 10. It could mean ten thousand, so leave it
            # for the field to reject, as "10,000" is.
            value = value.replace(".", ",")
        return value

    @staticmethod
    def normalize(text, point="."):
        """
        Accept a comma or a point before the decimals where that's unambiguous, and put
        ``point`` there.
        """
        text = text.strip()
        if len(text) > 1000:
            # Not a number, and slow to look through. The field says so.
            return text
        while text and unicodedata.category(text[-1]) == "Sc":
            text = text[:-1].rstrip()
        while text and unicodedata.category(text[0]) == "Sc":
            text = text[1:].lstrip()
        # Spaces can separate thousands. In "7 8" they're a slip, which the field
        # rejects.
        grouped = r"[-+]?\d{1,3}(\s\d{3})*([.,]\d*)?"
        if re.search(r"\s", text) and not re.fullmatch(grouped, text):
            return text
        plain = re.sub(r"\s", "", text)
        comma, dot = plain.rfind(","), plain.rfind(".")
        if comma >= 0 and dot >= 0:
            # Both are there, so the last one separates the decimals.
            thousands, decimal = (",", ".") if dot > comma else (".", ",")
            return plain.replace(thousands, "").replace(decimal, point)
        if plain.count(",") == 1 and len(plain) - comma - 1 != 3:
            return plain.replace(",", point)
        # "1,250" could mean either, so leave it for the field to reject.
        return plain


# Links and files


class URLInput(forms.URLInput):
    template_name = "backroom/widgets/url.html"

    def __init__(self, attrs=None, validator=None):
        super().__init__(attrs)
        self.validator = validator or URLValidator()

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        try:
            self.validator(value or "")
        except ValidationError:
            context["link"] = None
        else:
            context["link"] = value
        return context


class FileInput(forms.ClearableFileInput):
    template_name = "backroom/widgets/file.html"
    is_image = False
    # What pictures.py adds.
    can_edit = False
    max_size = None
    ratios = ""
    alt_name = focus_name = ""
    focus_point = ""
    thumbnail = ""
    alt_text = ""
    refuses = ""

    def value_from_datadict(self, data, files, name):
        # A new file replaces the old one, whether or not "Remove" is ticked.
        upload = files.get(name)
        return upload or super().value_from_datadict(data, files, name)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["is_image"] = self.is_image
        context["picture"] = {
            "can_edit": self.can_edit,
            "max_size": self.max_size,
            "ratios": self.ratios,
            "alt_name": self.alt_name,
            "focus_name": self.focus_name,
            "focus_point": self.focus_point,
            "thumbnail": self.thumbnail,
            "alt_text": self.alt_text,
            "refuses": self.refuses,
            # Without its folder, which may be longer than there's room for.
            "stored_name": str(value).rpartition("/")[2] if value else "",
        }
        return context


# Rich text


class RichTextEditor(forms.Textarea):
    """
    Stores HTML. Someone can submit HTML the editor would never produce, so
    clean it before showing it on a page.
    """

    template_name = "backroom/widgets/rich_text.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # Templates can't look up names with a dash.
        context["described_by"] = context["widget"]["attrs"].get("aria-describedby")
        return context

    class Media:
        css = {"all": ["backroom/vendor/trix.css"]}
        js = ["backroom/vendor/trix.js"]


# Lists of values


def add_unoffered(widget, groups, name, values, find_names):
    """
    Add options for stored values that aren't offered any more. A browser would choose
    another instead, or none, and saving would lose the value without a word. The field
    still refuses it.
    """
    offered = {str(o["value"]) for _, options, _ in groups for o in options}
    missing = [value for value in values if value not in offered]
    names = find_names(missing) if missing else {}
    for index, value in enumerate(missing, start=len(offered)):
        label = names.get(value, value)
        option = widget.create_option(name, value, label, True, index)
        groups.append((None, [option], index))
    return groups


class ItemSelect(forms.Select):
    """One item of an ``ArrayInput``."""

    def optgroups(self, name, value, attrs=None):
        groups = super().optgroups(name, value, attrs)
        return add_unoffered(self, groups, name, value, lambda _: {"": "---------"})


class ArrayInput(forms.Widget):
    """
    One box for each item of a PostgreSQL ``ArrayField``, instead of a single
    box where the items are split on commas.

    Whatever is stored has a box and is sent back, so that only the field decides
    what's allowed. Boxes that someone left empty are dropped.
    """

    template_name = "backroom/widgets/array.html"
    use_fieldset = True

    def __init__(self, item, attrs=None, prepare=None, stored=(), delimiter=None):
        super().__init__(attrs)
        self.item = item
        # As in Django's one box for all of them, where people type "red, blue". But not
        # if an item that's stored already has a comma in it.
        if any(delimiter and delimiter in str(value) for value in stored):
            delimiter = None
        self.delimiter = delimiter
        self.prepare = prepare or (lambda value: value)
        self.stored = [value if isinstance(value, str) else "" for value in stored]
        text = "".join(self.stored)
        # The kind of line breaks for new text, see keep_line_breaks().
        self.line_break = "\n" if "\n" in text and "\r\n" not in text else "\r\n"
        self.stored_blanks = sum(value in (None, "") for value in stored)

    def __deepcopy__(self, memo):
        clone = super().__deepcopy__(memo)
        clone.item = copy.deepcopy(self.item, memo)
        return clone

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        labelled = {"aria-label": pgettext("backroom", "Item")}
        context["items"] = [
            self.item.render(name, self.prepare(item), labelled) for item in value or []
        ]
        context["blank"] = self.item.render(name, None, labelled)
        return context

    def value_from_datadict(self, data, files, name):
        # The first value marks the field as present when there are no items.
        values = data.getlist(name) if hasattr(data, "getlist") else data.get(name)
        if values is None or isinstance(values, str):
            values = [values or ""]
        if len(values) == 1:
            # The page's script sends all of them as one, because Django refuses a form
            # with more than a thousand values. Without the script, "" comes first.
            values = read_array(values[0])
        elif values and values[0] == "":
            values = values[1:]
        read = []
        for value, old in zip(values, unchanged_items(self.stored, values)):
            value = re.sub(r"\r?\n", self.line_break, value) if old is None else old
            if self.delimiter:
                read += [part.strip() for part in value.split(self.delimiter)]
            else:
                read.append(value)
        found, blanks = [], self.stored_blanks
        for value in read:
            if value != "" or blanks > 0:
                found.append(value)
            blanks -= value == ""
        return found


def with_plain_breaks(text):
    """Text to compare with other text, whatever kinds of line breaks they have."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def unchanged_items(stored, sent):
    """
    For each item that was sent, the stored one with the same text, or None. They go by
    their text and not by their place, since items are added, removed and moved.
    """
    left = {}
    for item in reversed(stored):
        left.setdefault(with_plain_breaks(item), []).append(item)
    found = (left.get(with_plain_breaks(item)) for item in sent)
    return [items.pop() if items else None for items in found]


def read_array(text):
    """The items in one value that has them all, or else that value as the only one."""
    if text and text.startswith("["):
        try:
            found = json.loads(text)
        except ValueError:
            found = None
        if isinstance(found, list) and all(isinstance(v, str) for v in found):
            return found
    return [text] if text else []


class HiddenArrayInput(forms.HiddenInput):
    """What an ``ArrayField`` started with, for a form that compares it when it's saved."""

    def format_value(self, value):
        # Empty rather than "[]", which a form would take for an item.
        return json.dumps(["" if v is None else str(v) for v in value]) if value else ""

    def value_from_datadict(self, data, files, name):
        return read_array(super().value_from_datadict(data, files, name))


# Choosing related objects


class TwoListSelect(forms.SelectMultiple):
    """Two lists, what's available and what's chosen. Each can be searched."""

    template_name = "backroom/widgets/picker.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # The attributes go on the search box, which may stay empty.
        attrs = context["widget"]["attrs"]
        attrs.pop("multiple", None)
        if attrs.pop("required", False):
            attrs["aria-required"] = "true"
        return context

    @classmethod
    def from_subclass(cls, old):
        """For a project's own version of Django's box. What it does is kept, but not
        what it's drawn with, which needs a script of Django's admin."""
        new = copy.deepcopy(old)
        new.__class__ = type(type(old).__name__, (OwnTwoListSelect, type(old)), {})
        return new


class OwnTwoListSelect(TwoListSelect):
    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        attrs = context["widget"]["attrs"]
        # What Django's script looks for.
        for key in ("data-field-name", "data-is-stacked"):
            attrs.pop(key, None)
        names = str(attrs.pop("class", "")).split()
        if names := [
            n for n in names if n not in ("selectfilter", "selectfilterstacked")
        ]:
            attrs["class"] = " ".join(names)
        return context


class AutocompleteMixin:
    """
    Searches the server. The page holds only the chosen options, so it stays
    small however many objects there are.
    """

    template_name = "backroom/widgets/autocomplete.html"

    def __init__(self, field, admin_site, attrs=None, choices=(), using=None):
        super().__init__(attrs, choices)
        self.field = field
        self.admin_site = admin_site
        self.db = using

    def __deepcopy__(self, memo):
        clone = copy.copy(self)
        clone.attrs = self.attrs.copy()
        memo[id(self)] = clone
        return clone

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        attrs = context["widget"]["attrs"]
        context["multiple"] = attrs.pop("multiple", False)
        # The attributes go on the search box, which may stay empty.
        if attrs.pop("required", False):
            attrs["aria-required"] = "true"
        opts = self.field.model._meta
        query = urlencode(
            {
                "app_label": opts.app_label,
                "model_name": opts.model_name,
                "field_name": self.field.name,
            }
        )
        url = reverse("admin:autocomplete", current_app=self.admin_site.name)
        context["url"] = f"{url}?{query}"
        return context

    def optgroups(self, name, value, attrs=None):
        chosen = {str(v) for v in value if str(v)}
        options = []
        if not self.allow_multiple_selected and not self.is_required:
            options.append(self.create_option(name, "", "", not chosen, 0))
        if chosen:
            choices = self.choices
            remote = self.field.remote_field
            key = getattr(remote, "field_name", None) or remote.model._meta.pk.name
            attname = remote.model._meta.get_field(key).attname
            queryset = choices.queryset.using(self.db)
            try:
                found = list(queryset.filter(**{f"{attname}__in": chosen}))
            except (TypeError, ValueError, ValidationError):
                found = []
            options += [
                self.create_option(
                    name,
                    str(getattr(obj, attname)),
                    self.label(choices.field, obj),
                    True,
                    index,
                )
                for index, obj in enumerate(found, start=len(options))
            ]
        return [(None, options, 0)]

    def label(self, field, obj):
        text = field.label_from_instance(obj)
        # A field that has names of its own keeps them.
        return text if text != str(obj) else compat.lookup_label(self.admin_site, obj)


class AutocompleteSelect(AutocompleteMixin, forms.Select):
    pass


class AutocompleteSelectMultiple(AutocompleteMixin, forms.SelectMultiple):
    pass


class RawIdInput(forms.TextInput):
    """An ID typed by hand or looked up in a pop-up list."""

    template_name = "backroom/widgets/raw_id.html"
    is_list = False
    # Whether to put names next to the IDs.
    shows_names = True
    # Whether the names lead to the objects' pages. See check_names() in replacing.py.
    links_names = False
    # The objects that can be named, if not all. See check_names() in replacing.py.
    nameable = None
    # The project's own widget, if this stands in for one.
    source = None

    def __init__(self, rel, admin_site, attrs=None, using=None):
        super().__init__(attrs)
        self.rel = rel
        self.admin_site = admin_site
        self.db = using

    def __deepcopy__(self, memo):
        clone = copy.copy(self)
        clone.attrs = self.attrs.copy()
        memo[id(self)] = clone
        return clone

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["is_list"] = self.is_list
        context["lookup_url"] = self.lookup_url()
        context["names"] = self.names(value)
        return context

    @classmethod
    def from_subclass(cls, old):
        """
        For a widget of the project's own that builds on Django's. Its button needs Django's
        scripts, so it gets ours, but keeps what it says about the address and the value.
        """
        new = cls(old.rel, old.admin_site, attrs=keep_attrs(old), using=old.db)
        new.source = old
        return new

    def format_value(self, value):
        return (self.source or super()).format_value(value)

    def value_from_datadict(self, data, files, name):
        return (self.source or super()).value_from_datadict(data, files, name)

    def lookup_url(self):
        opts = self.rel.model._meta
        try:
            url = reverse(
                f"admin:{opts.app_label}_{opts.model_name}_changelist",
                current_app=self.admin_site.name,
            )
        except NoReverseMatch:
            return None
        if self.source:
            params = {**self.source.url_parameters(), compat.POPUP_VAR: 1}
        else:
            limits = self.rel.limit_choices_to
            params = compat.limits_as_params(limits() if callable(limits) else limits)
            params[compat.POPUP_VAR] = 1
            params[compat.TO_FIELD_VAR] = self.key
        return f"{url}?{urlencode(params)}"

    @property
    def key(self):
        if self.is_list:
            return self.rel.model._meta.pk.name
        if not hasattr(self.rel, "get_related_field"):
            return "pk"  # A project's stand-in for a relation.
        return self.rel.get_related_field().name

    def names(self, value):
        values = value if isinstance(value, (list, tuple)) else [value]
        values = [v for v in values if v not in (None, "")]
        if not values or not self.shows_names:
            return []
        if self.source and has_own_label(self.source):
            # Django asks for all of them at once.
            text, url = self.source.label_and_url_for_value(value)
            return [{"text": text, "url": url if self.links_names else None}]
        try:
            known = self.nameable
            if known is None:
                known = self.rel.model._default_manager.all()
            found = known.using(self.db).filter(**{f"{self.key}__in": values})
            return [{"text": obj, "url": self.url_of(obj)} for obj in found[:20]]
        except (TypeError, ValueError, ValidationError):
            return []

    def url_of(self, obj):
        if not self.links_names:
            return None
        opts = self.rel.model._meta
        try:
            return reverse(
                f"admin:{opts.app_label}_{opts.model_name}_change",
                args=[compat.quote(obj.pk)],
                current_app=self.admin_site.name,
            )
        except NoReverseMatch:
            return None


class RawIdListInput(RawIdInput):
    is_list = True
    # Django doesn't, so it takes permission. See check_names() in replacing.py.
    shows_names = False

    def format_value(self, value):
        if self.source:
            return self.source.format_value(value)
        if isinstance(value, str):
            return value
        return ",".join(str(item) for item in value or [])

    def value_from_datadict(self, data, files, name):
        if self.source:
            return self.source.value_from_datadict(data, files, name)
        value = data.get(name)
        if value is None:
            return None
        return [item.strip() for item in value.split(",") if item.strip()]


class RelatedWidget(forms.Widget):
    """Adds buttons to add, edit or view the related object in a pop-up."""

    template_name = "backroom/widgets/related.html"

    def __init__(self, widget, rel, admin_site, actions):
        self.widget = widget
        self.rel = rel
        self.admin_site = admin_site
        self.actions = actions
        super().__init__(widget.attrs)

    @classmethod
    def from_django(cls, wrapper, widget):
        """
        Django worked out the permissions for its own wrapper. Only choices of
        one object can be edited or deleted from here.
        """
        is_single = isinstance(widget, forms.Select) and not getattr(
            widget, "allow_multiple_selected", False
        )
        cascades = getattr(wrapper.rel, "on_delete", None) is CASCADE
        actions = {
            "add": wrapper.can_add_related,
            "change": is_single and wrapper.can_change_related,
            "view": is_single
            and wrapper.can_view_related
            and not wrapper.can_change_related,
            "delete": is_single and wrapper.can_delete_related and not cascades,
        }
        return cls(widget, wrapper.rel, wrapper.admin_site, actions)

    def __deepcopy__(self, memo):
        clone = copy.copy(self)
        clone.widget = copy.deepcopy(self.widget, memo)
        clone.attrs = clone.widget.attrs
        memo[id(self)] = clone
        return clone

    # Everything about the value is the inner widget's business.

    @property
    def is_hidden(self):
        return self.widget.is_hidden

    @property
    def needs_multipart_form(self):
        return self.widget.needs_multipart_form

    @property
    def media(self):
        return self.widget.media

    @property
    def use_fieldset(self):
        return self.widget.use_fieldset

    @property
    def choices(self):
        return self.widget.choices

    @choices.setter
    def choices(self, value):
        self.widget.choices = value

    def value_from_datadict(self, data, files, name):
        return self.widget.value_from_datadict(data, files, name)

    def value_omitted_from_data(self, data, files, name):
        return self.widget.value_omitted_from_data(data, files, name)

    def id_for_label(self, id_):
        return self.widget.id_for_label(id_)

    def get_context(self, name, value, attrs):
        self.widget.is_required = self.is_required
        opts = self.rel.model._meta
        source = self.rel.field.model._meta
        query = urlencode(
            {
                compat.TO_FIELD_VAR: self.rel.get_related_field().name,
                compat.POPUP_VAR: 1,
                compat.SOURCE_MODEL_VAR: f"{source.app_label}.{source.model_name}",
            }
        )

        def url(action, *args):
            path = reverse(
                f"admin:{opts.app_label}_{opts.model_name}_{action}",
                args=args,
                current_app=self.admin_site.name,
            )
            # Deleting is offered inside the pop-up, away from the field itself.
            offer = "&_deletable=1" if self.actions.get("delete") else ""
            return f"{path}?{query}{offer}"

        def allowed(action):
            return self.actions.get(action)

        return {
            "inner": self.widget.render(name, value, attrs),
            "model": opts.verbose_name,
            "model_key": opts.label_lower,
            "add_url": url("add") if allowed("add") else None,
            "change_url": url("change", "__id__") if allowed("change") else None,
            "view_url": url("change", "__id__") if allowed("view") else None,
        }


def keep_attrs(old):
    """
    Django's admin classes ("vTextField") and sizes only make sense with its
    stylesheet. Anything the project set itself stays.
    """
    attrs = {k: v for k, v in old.attrs.items() if k not in ("size", "data-context")}
    classes = [
        name
        for name in str(attrs.pop("class", "")).split()
        if not (name[0] == "v" and name[1:2].isupper())
        and name not in ("selectfilter", "selectfilterstacked", "radiolist", "inline")
    ]
    if classes:
        attrs["class"] = " ".join(classes)
    return attrs


def has_own_label(widget):
    name = "label_and_url_for_value"
    return all(
        getattr(type(widget), name) is not getattr(cls, name)
        for cls in (
            admin_widgets.ForeignKeyRawIdWidget,
            admin_widgets.ManyToManyRawIdWidget,
        )
    )


# For a form on a page of the project's own


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, attrs=None):
        # Without a step, browsers refuse a value that has seconds.
        super().__init__({"step": "any", **(attrs or {})}, format="%Y-%m-%dT%H:%M:%S")
