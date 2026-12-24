"""
Optional filters for ``list_filter``, used with a field name::

    list_filter = [
        "status",
        ("supplier", AutocompleteFilter),
        ("unit_price", NumberRangeFilter),
    ]

Ordinary filters already appear as dropdowns and need nothing from here.
"""

import datetime
import re

from django import forms
from django.db import models
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from .compat import (
    FieldListFilter,
    IncorrectLookupParameters,
    RelatedFieldListFilter,
    last_value,
    searchable_admin,
)
from .widgets import DateInput, NumberInput

__all__ = [
    "AutocompleteFilter",
    "DateRangeFilter",
    "FormFilter",
    "MultipleChoiceFilter",
    "NumberRangeFilter",
    "TextFilter",
]


class FormFilter(FieldListFilter):
    """
    A filter the user types into. Subclasses set ``inputs``, mapping a lookup
    to a form field, and may override ``apply()``.
    """

    inputs = {}

    def __init__(self, field, request, params, model, model_admin, field_path):
        self.field_path = field_path
        data = {
            name: last_value(params[name])
            for name in self.expected_parameters()
            if params.get(name)
        }
        super().__init__(field, request, params, model, model_admin, field_path)
        self.form = forms.Form(data or None, auto_id=f"filter-{field_path}-%s")
        for lookup, form_field in self.inputs.items():
            self.form.fields[f"{field_path}__{lookup}"] = self.prepare(form_field())
        self.values = {}
        if self.form.is_bound:
            # A mistake in one box doesn't switch off the other.
            self.form.full_clean()
            cleaned = self.form.cleaned_data
            self.values = {
                lookup: cleaned[f"{field_path}__{lookup}"]
                for lookup in self.inputs
                if cleaned.get(f"{field_path}__{lookup}") not in (None, "")
            }
            self.check()

    def prepare(self, form_field):
        """Adjust an input to the model's field, ``self.field``."""
        return form_field

    def check(self):
        """Add errors to ``self.form`` for values that don't work together."""

    def expected_parameters(self):
        return [f"{self.field_path}__{lookup}" for lookup in self.inputs]

    def queryset(self, request, queryset):
        return self.apply(queryset, self.values) if self.values else queryset

    def apply(self, queryset, values):
        return queryset.filter(
            **{f"{self.field_path}__{lookup}": v for lookup, v in values.items()}
        )

    def summary(self):
        """What the filter's button says while it is in use."""
        return ", ".join(str(value) for value in self.values.values())

    def choices(self, changelist):
        # Lets the filter be cleared if Django's own admin shows this list.
        yield {
            "selected": not self.values,
            "query_string": changelist.get_query_string(
                dict.fromkeys(self.expected_parameters())
            ),
            "display": _("All"),
        }

    def get_facet_counts(self, pk_attname, filtered_qs):
        return {}


class TextFilter(FormFilter):
    inputs = {
        "icontains": lambda: forms.CharField(
            label=pgettext_lazy("backroom", "Contains"), required=False
        )
    }

    def __init__(self, field, request, params, model, model_admin, field_path):
        self.is_html = field_path in (
            getattr(model_admin, "rich_text_fields", None) or ()
        )
        super().__init__(field, request, params, model, model_admin, field_path)

    def apply(self, queryset, values):
        if self.is_html:
            # "&" is stored as "&amp;", and "div" is part of a tag, not of the text.
            text = escape(values["icontains"])
            text = text.replace("&#x27;", "'").replace("&quot;", '"')
            values = {
                "icontains": text,
                "iregex": rf"(^|>)[^<]*{re.escape(text)}",
            }
        return super().apply(queryset, values)


class RangeFilter(FormFilter):
    def check(self):
        low, high = self.values.get("gte"), self.values.get("lte")
        if low is not None and high is not None and low > high:
            self.form.add_error(
                f"{self.field_path}__lte", _("This is before the start of the range.")
            )

    def summary(self):
        low, high = self.values.get("gte"), self.values.get("lte")
        if low is None and high is None:
            return ""
        if low is None:
            return _("up to %s") % self.show(high)
        if high is None:
            return _("from %s") % self.show(low)
        return f"{self.show(low)} – {self.show(high)}"

    def show(self, value):
        return value


class NumberRangeFilter(RangeFilter):
    inputs = {
        "gte": lambda: forms.DecimalField(
            label=pgettext_lazy("backroom", "From"),
            required=False,
            widget=NumberInput({"class": "br-number"}),
        ),
        "lte": lambda: forms.DecimalField(
            label=pgettext_lazy("backroom", "To"),
            required=False,
            widget=NumberInput({"class": "br-number"}),
        ),
    }

    def prepare(self, form_field):
        # Refuse what the field itself would, such as "1.250" for a price. It could
        # mean a thousand.
        places = getattr(self.field, "decimal_places", None)
        if isinstance(self.field, models.IntegerField):
            places = 0
        if places is None:
            return form_field
        return forms.DecimalField(
            label=form_field.label,
            required=False,
            widget=form_field.widget,
            decimal_places=places,
        )


class DateRangeFilter(RangeFilter):
    """Both ends are included, also for fields that store a time."""

    inputs = {
        "gte": lambda: forms.DateField(
            label=pgettext_lazy("backroom", "From"), required=False, widget=DateInput
        ),
        "lte": lambda: forms.DateField(
            label=pgettext_lazy("backroom", "To"), required=False, widget=DateInput
        ),
    }

    def show(self, value):
        from django.utils.formats import date_format

        return date_format(value, "SHORT_DATE_FORMAT")

    def apply(self, queryset, values):
        if not isinstance(self.field, models.DateTimeField):
            return super().apply(queryset, values)
        lookups = {}
        if "gte" in values:
            lookups["gte"] = self.midnight(values["gte"])
        if "lte" in values:
            lookups["lt"] = self.midnight(values["lte"] + datetime.timedelta(days=1))
        return super().apply(queryset, lookups)

    @staticmethod
    def midnight(day):
        from django.conf import settings

        moment = datetime.datetime.combine(day, datetime.time.min)
        return timezone.make_aware(moment) if settings.USE_TZ else moment


class AutocompleteFilter(RelatedFieldListFilter):
    """
    Search for a related object instead of listing them all. The related
    ``ModelAdmin`` needs ``search_fields``; without them this is a dropdown.
    """

    def __init__(self, field, request, params, model, model_admin, field_path):
        self.related_admin = searchable_admin(
            model_admin.admin_site, field.remote_field.model, request
        )
        super().__init__(field, request, params, model, model_admin, field_path)

    @property
    def searches(self):
        return self.related_admin is not None

    def has_output(self):
        return self.searches or super().has_output()

    def field_choices(self, field, request, model_admin):
        if not self.searches:
            return super().field_choices(field, request, model_admin)
        # Only the chosen object is needed, to show its name.
        if not self.lookup_val:
            return []
        value = last_value(self.lookup_val)
        target = field.target_field.name
        try:
            chosen = (
                self.related_admin.get_queryset(request)
                .filter(**{target: value})
                .first()
            )
        except (TypeError, ValueError, forms.ValidationError):
            return []
        if chosen is None:
            return []
        return [(value, str(self.related_admin.get_lookup_label(chosen)))]


class MultipleChoiceFilter(FieldListFilter):
    """
    Pick any number of a field's choices, or of the objects it leads to. The list has
    what matches one of them.
    """

    is_multiple = True

    def __init__(self, field, request, params, model, model_admin, field_path):
        self.lookup_kwarg = f"{field_path}__in"
        # What an ordinary filter for this field uses, so that links to it still work.
        self.others = [f"{field_path}__exact"]
        if field.is_relation:
            target = getattr(field, "target_field", None) or field.model._meta.pk
            self.others.append(f"{field_path}__{target.name}__exact")
        super().__init__(field, request, params, model, model_admin, field_path)
        self.empty = model_admin.get_empty_value_display()
        self.options = self.find_options(request, model_admin)
        self.chosen = self.read(request)

    def find_options(self, request, model_admin):
        """What's in the address, the label and the query, for each."""
        field, path = self.field, self.field_path
        if field.is_relation:
            ordering = ()
            if hasattr(self, "field_admin_ordering"):
                ordering = self.field_admin_ordering(field, request, model_admin)
            found = field.get_choices(include_blank=False, ordering=ordering or ())
        elif getattr(field, "flatchoices", None):
            found = [pair for pair in field.flatchoices if pair[0] not in (None, "")]
        elif isinstance(field, models.BooleanField):
            found = [(True, _("Yes")), (False, _("No"))]
        else:
            values = model_admin.get_queryset(request).order_by(path)
            values = values.values_list(path, flat=True).distinct()
            found = [(value, value) for value in values if value not in (None, "")]
        options = [
            (self.quote(value), label, models.Q(**{f"{path}__in": [value]}))
            for value, label in found
        ]
        if getattr(field, "null", False) or (
            field.is_relation and not (field.many_to_one or field.one_to_one)
        ):
            nothing = models.Q(**{f"{path}__isnull": True})
            if isinstance(field, (models.CharField, models.TextField)):
                nothing |= models.Q(**{path: ""})
            options.append((self.NOTHING, self.empty, nothing))
        return options

    # A comma keeps values apart, because an older Django only keeps one for each name.
    NOTHING = "~"

    @staticmethod
    def quote(value):
        text = str(value)
        for character in "%,~":
            text = text.replace(character, f"%{ord(character):02X}")
        return text

    def read(self, request):
        found = [
            part
            for text in request.GET.getlist(self.lookup_kwarg)
            for part in text.split(",")
        ]
        for name in self.others:
            found += [self.quote(text) for text in request.GET.getlist(name)]
        return {part for part in found if part}

    def expected_parameters(self):
        return [self.lookup_kwarg, *self.others]

    def has_output(self):
        return len(self.options) > 1 or bool(self.chosen)

    def queryset(self, request, queryset):
        if not self.chosen:
            return queryset
        wanted = [query for key, _label, query in self.options if key in self.chosen]
        if len(wanted) < len(self.chosen):
            # One of them was deleted since, or someone changed the address.
            raise IncorrectLookupParameters
        either = wanted[0]
        for query in wanted[1:]:
            either |= query
        return queryset.filter(either)

    def get_facet_counts(self, pk_attname, filtered_qs):
        return {
            f"{index}__c": models.Count(pk_attname, filter=query)
            for index, (_key, _label, query) in enumerate(self.options)
        }

    def choices(self, changelist):
        counts = None
        if getattr(changelist, "add_facets", False):
            counts = self.get_facet_queryset(changelist)
        # Django's own admin shows links. There, each adds its choice or takes it away.
        yield {
            "selected": not self.chosen,
            "query_string": changelist.get_query_string(
                dict.fromkeys(self.expected_parameters())
            ),
            "display": _("All"),
        }
        for index, (key, label, _query) in enumerate(self.options):
            wanted = self.chosen ^ {key}
            keys = [option[0] for option in self.options if option[0] in wanted]
            yield {
                "selected": key in self.chosen,
                "value": key,
                "query_string": changelist.get_query_string(
                    {self.lookup_kwarg: ",".join(keys) or None}, self.others
                ),
                "display": label
                if counts is None
                else f"{label} ({counts[f'{index}__c']})",
            }
