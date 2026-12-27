"""Puts our widgets where Django's admin has its own, and tells them what they need."""

import django
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.utils.translation import gettext, pgettext
from django.utils.translation import gettext_lazy as _

from . import compat, light, maps
from .compat import admin_widgets
from .widgets import (
    ArrayInput,
    AutocompleteSelect,
    AutocompleteSelectMultiple,
    DateInput,
    DateTimeInput,
    FileInput,
    HiddenArrayInput,
    ItemSelect,
    NumberInput,
    RawIdInput,
    RawIdListInput,
    RelatedWidget,
    RichTextEditor,
    SplitDateTimeInput,
    TimeInput,
    TwoListSelect,
    URLInput,
    add_unoffered,
    keep_attrs,
    with_plain_breaks,
)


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


def number(old):
    attrs = keep_attrs(old)
    for name in ("min", "max", "step"):
        attrs.pop(name, None)
    attrs["class"] = f"br-number {attrs.get('class', '')}".strip()
    new = NumberInput(attrs)
    new.is_localized = old.is_localized
    return new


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


def is_own_two_lists(widget):
    """
    The same for Django's box with two lists. Its own ``render()`` may stay: it mostly
    puts something around what Django draws, and gets ours for that.
    """
    base = admin_widgets.FilteredSelectMultiple
    return isinstance(widget, base) and type(widget).template_name == base.template_name


def replacement_for(widget, subclasses=False):
    """
    What makes our version of a widget. A class of the project's own is kept, unless
    `subclasses` is on and it's still drawn with Django's template.
    """
    if not subclasses:
        if type(widget) not in REPLACEMENTS and is_own_raw_id(widget):
            is_list = isinstance(widget, admin_widgets.ManyToManyRawIdWidget)
            return (RawIdListInput if is_list else RawIdInput).from_subclass
        if type(widget) not in REPLACEMENTS and is_own_two_lists(widget):
            return TwoListSelect.from_subclass
        return REPLACEMENTS.get(type(widget))
    for cls in type(widget).__mro__:
        if cls in REPLACEMENTS:
            same = getattr(cls, "template_name", None) == widget.template_name
            return REPLACEMENTS[cls] if same else None
    return None


def adapt_parts(field, widget):
    """For a field in several boxes, such as an amount and its currency."""
    if type(widget).__module__.startswith("backroom."):
        return
    widget.use_fieldset = True  # A label can only be for one box.
    widget.widgets = [
        make(part) if (make := REPLACEMENTS.get(type(part))) else part
        for part in widget.widgets
    ]
    for part, box in zip(getattr(field, "fields", ()), widget.widgets):
        if isinstance(box, NumberInput):
            # Each part is read by a field of its own, localized or not.
            box.is_localized = getattr(part, "localize", False)
    if type(widget).__module__.startswith("djmoney."):
        widget.template_name = "backroom/widgets/money.html"
        labels = [pgettext("backroom", "Amount"), pgettext("backroom", "Currency")]
        for part, label in zip(widget.widgets, labels):
            part.attrs.setdefault("aria-label", label)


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
    simple_ones = (forms.TextInput, forms.Textarea, forms.NumberInput, forms.Select)
    if type(item) not in simple_ones and type(item) not in REPLACEMENTS:
        return
    if type(item) is forms.Select:
        item = ItemSelect(item.attrs, item.choices)
    elif make := REPLACEMENTS.get(type(item)):
        item = make(item)
    if isinstance(item, forms.Textarea):
        item.attrs = {**item.attrs, "rows": 1}
    stored = form.get_initial_for_field(field, name)
    if not isinstance(stored, (list, tuple)):
        stored = ()
    # A comma can be part of a number, and of a list in the list.
    is_text = isinstance(item, (forms.TextInput, forms.Textarea)) and not isinstance(
        item, NumberInput
    )
    parts = getattr(field.base_field, "delimiter", None)
    field.widget = ArrayInput(
        item,
        prepare=field.base_field.prepare_value,
        stored=stored,
        delimiter=field.delimiter if is_text and parts != field.delimiter else None,
    )
    # The field joins its items into one string for display. Keep them apart.
    field.prepare_value = lambda value: value
    field.hidden_widget = HiddenArrayInput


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


def accept_iso(field, widget):
    """
    Browsers send a date as 2026-05-06, whatever the page looks like. A field with formats
    of its own may not know that one, or read it with the day and the month swapped.
    """
    if isinstance(widget, SplitDateTimeInput):
        for part, box in zip(getattr(field, "fields", ()), widget.widgets):
            accept_iso(part, box)
    formats = {DateInput: ["%Y-%m-%d"], TimeInput: ["%H:%M:%S", "%H:%M"]}
    if type(widget) in formats and hasattr(field, "input_formats"):
        field.input_formats = [*formats[type(widget)], *field.input_formats]


def put(field, new, wrapper=None):
    """Give a field this widget, and the widget what it takes from its field."""
    if isinstance(new, FileInput):
        new.is_image = isinstance(field, forms.ImageField)
    new.is_required = field.required
    new.is_localized = field.localize
    accept_iso(field, new)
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
            adapt_parts(field, old)
        if make is None and wrapper is None and name not in rich_text:
            continue
        new = make(old) if make else old
        if make and hasattr(new, "admin_site"):
            new.admin_site = compat.copy_of(new.admin_site, admin)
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
        if isinstance(field.widget, RelatedWidget):
            field.widget.admin_site = compat.copy_of(field.widget.admin_site, admin)


def keep_line_breaks(form):
    """
    Text that's unchanged keeps each line break as it's stored. Otherwise saving a form
    would rewrite it, and log that, because browsers send all of them as "\\r\\n". Text
    that did change keeps "\\n" if it had no other kind, and else gets what browsers send.
    """
    for name, form_field in form.fields.items():
        key = form.add_prefix(name)
        text = form.data.get(key)
        if not isinstance(form_field.widget, forms.Textarea) or not text:
            continue
        stored = form.get_initial_for_field(form_field, name)
        if not isinstance(stored, str):
            stored = ""
        plain = text.replace("\r\n", "\n")
        if with_plain_breaks(text) == with_plain_breaks(stored):
            wanted = stored
        elif "\n" in stored and "\r\n" not in stored:
            wanted = plain
        else:
            wanted = plain.replace("\n", "\r\n")
        if wanted != text:
            form.data = form.data.copy()
            form.data[key] = wanted


# For a form on a page of the project's own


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
