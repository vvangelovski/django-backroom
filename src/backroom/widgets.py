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

import django
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, URLValidator
from django.db.models import CASCADE
from django.forms.utils import to_current_timezone
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext, pgettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from . import compat, light, maps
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
        value = self.normalize(text)
        if self.is_whole and re.fullmatch(r"-?\d{1,3}\.\d{3}", value):
            # Django reads "10.000" as 10. It could mean ten thousand, so leave it
            # for the field to reject, as "10,000" is.
            value = value.replace(".", ",")
        return value

    @staticmethod
    def normalize(text):
        """Accept a comma as the decimal separator where that's unambiguous."""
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
            thousands = "," if dot > comma else "."
            return plain.replace(thousands, "").replace(",", ".")
        if plain.count(",") == 1 and len(plain) - comma - 1 != 3:
            return plain.replace(",", ".")
        # "1,250" could mean either, so leave it for the field to reject.
        return plain


def explain_number(field, is_whole):
    """Say what a number has to look like, unless the project has its own message."""
    own, usual = field.error_messages, type(field).default_error_messages
    if "invalid" not in own or own["invalid"] != usual.get("invalid"):
        return  # Without one, it's text in a box for numbers.
    field.error_messages["invalid"] = (
        _("Enter a whole number, with only digits in it, such as 1250.")
        if is_whole
        else _("Enter a number such as 1250.50, with one point or comma in it.")
    )


def number(old):
    attrs = keep_attrs(old)
    for name in ("min", "max", "step"):
        attrs.pop(name, None)
    attrs["class"] = f"br-number {attrs.get('class', '')}".strip()
    return NumberInput(attrs)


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

    def __init__(self, item, attrs=None, prepare=None, stored=()):
        super().__init__(attrs)
        self.item = item
        self.prepare = prepare or (lambda value: value)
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
        found, blanks = [], self.stored_blanks
        for value in values:
            if value != "" or blanks > 0:
                found.append(value)
            blanks -= value == ""
        return found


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


def split_array(form, name, field):
    """Give a ``SimpleArrayField`` one box per item, if its items fit in one."""
    module = type(field).__module__
    # Checked by name, because importing it needs a PostgreSQL driver.
    if module != "django.contrib.postgres.forms.array" or (
        type(field).__name__ != "SimpleArrayField"
    ):
        return
    if type(field.widget) not in (forms.TextInput, admin_widgets.AdminTextInputWidget):
        return  # The project chose something else.
    item = field.base_field.widget
    if type(item) not in (forms.TextInput, forms.NumberInput, forms.Select) and (
        type(item) not in REPLACEMENTS
    ):
        return
    if type(item) is forms.Select:
        item = ItemSelect(item.attrs, item.choices)
    elif make := REPLACEMENTS.get(type(item)):
        item = make(item)
    stored = form.get_initial_for_field(field, name)
    if not isinstance(stored, (list, tuple)):
        stored = ()
    field.widget = ArrayInput(
        item, prepare=field.base_field.prepare_value, stored=stored
    )
    # The field joins its items into one string for display. Keep them apart.
    field.prepare_value = lambda value: value
    field.hidden_widget = HiddenArrayInput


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
    # Whether the names lead to the objects' pages. See check_names().
    links_names = False
    # The objects that can be named, if not all. See check_names().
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
    # Django doesn't, so it takes permission. See check_names().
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


# Swapping them in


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


def radio(old):
    in_a_row = "inline" in str(old.attrs.get("class", "")).split()
    attrs = keep_attrs(old)
    if in_a_row:
        attrs["class"] = f"br-choices-row {attrs.get('class', '')}".strip()
    return forms.RadioSelect(attrs)


def simple(widget_class):
    return lambda old: widget_class(attrs=keep_attrs(old))


def autocomplete(widget_class):
    return lambda old: widget_class(
        # Before Django 3.2, it had the relation.
        getattr(old, "field", None) or old.rel.field,
        old.admin_site,
        attrs=keep_attrs(old),
        using=old.db,
    )


def raw_id(widget_class):
    return lambda old: widget_class(
        old.rel, old.admin_site, attrs=keep_attrs(old), using=old.db
    )


# Keyed by exact class: a project's own subclass is deliberate, so it's kept.
REPLACEMENTS = {
    admin_widgets.AdminTextInputWidget: simple(forms.TextInput),
    admin_widgets.AdminTextareaWidget: simple(forms.Textarea),
    admin_widgets.AdminEmailInputWidget: simple(forms.EmailInput),
    admin_widgets.AdminURLFieldWidget: lambda old: URLInput(
        keep_attrs(old), old.validator
    ),
    admin_widgets.AdminIntegerFieldWidget: number,
    admin_widgets.AdminBigIntegerFieldWidget: number,
    forms.NumberInput: number,
    admin_widgets.AdminUUIDInputWidget: simple(forms.TextInput),
    admin_widgets.AdminDateWidget: simple(DateInput),
    admin_widgets.AdminTimeWidget: simple(TimeInput),
    admin_widgets.AdminSplitDateTime: simple(SplitDateTimeInput),
    admin_widgets.AdminFileWidget: simple(FileInput),
    admin_widgets.AdminRadioSelect: radio,
    admin_widgets.FilteredSelectMultiple: simple(TwoListSelect),
    admin_widgets.ForeignKeyRawIdWidget: raw_id(RawIdInput),
    admin_widgets.ManyToManyRawIdWidget: raw_id(RawIdListInput),
    admin_widgets.AutocompleteSelect: autocomplete(AutocompleteSelect),
    admin_widgets.AutocompleteSelectMultiple: autocomplete(AutocompleteSelectMultiple),
}
if hasattr(admin_widgets, "BaseAdminDateWidget"):
    # New in Django 4.2.
    REPLACEMENTS[admin_widgets.BaseAdminDateWidget] = simple(DateInput)
    REPLACEMENTS[admin_widgets.BaseAdminTimeWidget] = simple(TimeInput)


def explain_moment(field):
    """With only a date, Django says "Enter a valid time" about an empty box."""
    usual = forms.SplitDateTimeField.default_error_messages
    for code, text in {
        "invalid_date": _("Enter a date as well."),
        "invalid_time": _("Enter a time as well."),
    }.items():
        if field.error_messages.get(code) == usual[code]:
            field.error_messages[code] = text


def refuses_negatives(field):
    return any(
        isinstance(validator, MinValueValidator)
        and not callable(validator.limit_value)
        and validator.limit_value >= 0
        for validator in field.validators
    )


def check_names(form, request):
    """Name and link the objects behind IDs, for users who may view them."""
    for field in form.fields.values():
        widget = getattr(field.widget, "widget", field.widget)
        if isinstance(widget, RawIdInput):
            related = compat.admin_for(widget.admin_site, widget.rel.model)
            may_open = related and related.has_view_or_change_permission(request)
            widget.links_names = bool(may_open)
            if widget.is_list:
                widget.shows_names = widget.links_names
                if may_open:
                    # Not all of them, if the related admin hides some.
                    widget.nameable = related.get_queryset(request)


def keep_unoffered(form, request, admin_site):
    """
    Show what's stored in drop-downs, look-ups and lists of choices, also if it isn't
    offered any more. A new object has nothing stored yet.
    """
    instance = getattr(form, "instance", None)
    if instance is None or instance._state.adding:
        return
    for name, field in form.fields.items():
        widget = getattr(field.widget, "widget", field.widget)
        if not isinstance(widget, forms.widgets.ChoiceWidget):
            continue
        stored = field.prepare_value(form.get_initial_for_field(field, name))
        if not isinstance(stored, (list, tuple, set)):
            stored = [stored]
        stored = {str(value) for value in stored if value not in (None, "")}
        if stored:
            show_stored(widget, stored, namer(field, request, admin_site))


def show_stored(widget, stored, find_names):
    usual = widget.optgroups

    def optgroups(name, value, attrs=None):
        chosen = [v for v in map(str, value) if v in stored]
        return add_unoffered(
            widget, usual(name, value, attrs), name, chosen, find_names
        )

    widget.optgroups = optgroups


def namer(field, request, admin_site):
    """What to call stored values. Related objects have a name for who may view them."""
    queryset = getattr(field, "queryset", None)
    if queryset is None:
        return lambda values: {}

    def names(values):
        related = compat.admin_for(admin_site, queryset.model)
        if not related or not related.has_view_or_change_permission(request):
            return {}
        key = getattr(field, "to_field_name", None) or "pk"
        known = related.get_queryset(request).using(queryset.db)
        try:
            return {
                str(obj.serializable_value(key)): field.label_from_instance(obj)
                for obj in known.filter(**{f"{key}__in": values})
            }
        except (TypeError, ValueError, ValidationError):
            return {}

    return names


def has_own_label(widget):
    name = "label_and_url_for_value"
    return all(
        getattr(type(widget), name) is not getattr(cls, name)
        for cls in (
            admin_widgets.ForeignKeyRawIdWidget,
            admin_widgets.ManyToManyRawIdWidget,
        )
    )


def is_own_raw_id(widget):
    """
    A project's subclass of Django's box for an ID that can be drawn like ours: it doesn't
    choose a template or fill it in another way.
    """
    base = admin_widgets.ForeignKeyRawIdWidget
    kept = ("template_name", "get_context", "render")
    return type(widget) is not base and any(
        isinstance(widget, cls)
        and all(getattr(type(widget), n, None) is getattr(cls, n, None) for n in kept)
        and "Media" not in vars(type(widget))
        for cls in (admin_widgets.ManyToManyRawIdWidget, base)
    )


def replacement_for(widget, subclasses=False):
    """
    What makes our version of a widget. A class of the project's own is kept, unless
    `subclasses` is on and it's still drawn with Django's template.
    """
    if not subclasses:
        if type(widget) not in REPLACEMENTS and is_own_raw_id(widget):
            is_list = isinstance(widget, admin_widgets.ManyToManyRawIdWidget)
            return (RawIdListInput if is_list else RawIdInput).from_subclass
        return REPLACEMENTS.get(type(widget))
    for cls in type(widget).__mro__:
        if cls in REPLACEMENTS:
            same = getattr(cls, "template_name", None) == widget.template_name
            return REPLACEMENTS[cls] if same else None
    return None


def adapt_parts(widget):
    """For a field in several boxes, such as an amount and its currency."""
    if type(widget).__module__.startswith("backroom."):
        return
    widget.use_fieldset = True  # A label can only be for one box.
    widget.widgets = [
        make(part) if (make := REPLACEMENTS.get(type(part))) else part
        for part in widget.widgets
    ]
    if type(widget).__module__.startswith("djmoney."):
        widget.template_name = "backroom/widgets/money.html"
        labels = [pgettext("backroom", "Amount"), pgettext("backroom", "Currency")]
        for part, label in zip(widget.widgets, labels):
            part.attrs.setdefault("aria-label", label)


CLEARABLE = (
    '<span class="br-clearable" data-controller="br-clearable" '
    'data-action="input->br-clearable#typed">{0} '
    '<label class="flex w-fit items-center gap-2 pt-1">{3} {2}</label></span>'
)


def adapt_translation(widget):
    """The boxes of django-modeltranslation."""
    if type(widget).__name__ == "ClearableWidgetWrapper":
        # Has a tick for "nothing", which its script takes away when someone types.
        widget.template = CLEARABLE
        if make := replacement_for(widget.widget):
            widget.widget = make(widget.widget)
        widget = widget.widget
    if "mt-bidi" in str(widget.attrs.get("class", "")).split():
        widget.attrs["dir"] = "rtl"


def put(field, new, wrapper=None):
    """Give a field this widget, and the widget what it takes from its field."""
    if isinstance(new, FileInput):
        new.is_image = isinstance(field, forms.ImageField)
    new.is_required = field.required
    new.is_localized = field.localize
    if hasattr(new, "choices") and hasattr(field, "choices"):
        new.choices = field.choices
    if wrapper is not None:
        around = RelatedWidget.from_django(wrapper, new)
        if any(around.actions.values()):
            around.is_required = field.required
            new = around
    field.widget = new


def replace_widgets(form, admin=None, subclasses=False):
    """Swap Django's admin widgets for ours on a form instance."""
    rich_text = getattr(admin, "rich_text_fields", None) or ()
    for name, field in form.fields.items():
        split_array(form, name, field)
        old = field.widget
        if type(old).__module__ == "modeltranslation.widgets" or "mt" in str(
            old.attrs.get("class", "")
        ):
            adapt_translation(old)
        wrapper = None
        if isinstance(old, admin_widgets.RelatedFieldWidgetWrapper):
            wrapper, old = old, old.widget
        make = (
            replacement_for(old, subclasses)
            or maps.make_for(old)
            or light.make_for(old)
        )
        if make is None and isinstance(old, forms.MultiWidget):
            adapt_parts(old)
        if make is None and wrapper is None and name not in rich_text:
            continue
        new = make(old) if make else old
        if name in rich_text and isinstance(new, forms.Textarea):
            new = RichTextEditor(attrs=new.attrs)
        if isinstance(new, NumberInput):
            new.is_whole = isinstance(field, forms.IntegerField) and not isinstance(
                field, (forms.FloatField, forms.DecimalField)
            )
            explain_number(field, new.is_whole)
            if refuses_negatives(field):
                # Phone keypads for numbers have no minus sign.
                mode = "numeric" if new.is_whole else "decimal"
                new.attrs.setdefault("inputmode", mode)
        if isinstance(new, TwoListSelect):
            # Django's advice for its own box, which works differently.
            hint = gettext(
                "Hold down “Control”, or “Command” on a Mac, to select more than one."
            )
            field.help_text = str(field.help_text).replace(hint, "").strip()
        if isinstance(new, SplitDateTimeInput):
            explain_moment(field)
        if isinstance(new, maps.MapInput):
            stored = form.get_initial_for_field(field, name)
            new.stored = stored if hasattr(stored, "srid") else None
            maps.explain(field)
        put(field, new, wrapper)


# For a form on a page of the project's own


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, attrs=None):
        # Without a step, browsers refuse a value that has seconds.
        super().__init__({"step": "any", **(attrs or {})}, format="%Y-%m-%dT%H:%M:%S")


PLAIN = {
    forms.DateInput: (DateInput, ["%Y-%m-%d"]),
    forms.TimeInput: (TimeInput, ["%H:%M", "%H:%M:%S"]),
    forms.ClearableFileInput: (FileInput, []),
}
if django.VERSION >= (3, 1):
    # Older ones can't read what the browser sends.
    PLAIN[forms.DateTimeInput] = (DateTimeInput, [])
# These send something else than Django's, which only our own forms can read.
KEPT = (forms.NumberInput,)


def dress_up(form):
    """
    Give a form our widgets just to draw it. The form that reads what's sent still has
    the widgets of its class, so this leaves out those that wouldn't get along.
    """
    for field in form.fields.values():
        old = field.widget
        is_wrapped = isinstance(old, admin_widgets.RelatedFieldWidgetWrapper)
        inner = old.widget if is_wrapped else old
        make = None if isinstance(old, KEPT) else REPLACEMENTS.get(type(old))
        plain, formats = PLAIN.get(type(old), (None, []))
        is_as_made = not getattr(old, "format", None) and (
            getattr(old, "input_type", None) == getattr(type(old), "input_type", None)
        )
        if (
            plain
            and is_as_made
            and {*formats} <= {*getattr(field, "input_formats", [])}
        ):
            make = simple(plain)
        if is_wrapped:
            make = REPLACEMENTS.get(type(inner), lambda same: same)
        if make is None:
            continue
        put(field, make(inner), old if is_wrapped else None)
