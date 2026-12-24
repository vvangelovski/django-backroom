"""Links that narrow a list by year, month and day (``date_hierarchy``)."""

import datetime

from django.db import models
from django.utils import formats, timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from . import compat


def date_drilldown(changelist):
    name = changelist.date_hierarchy
    if not name:
        return None
    field = compat.get_fields_from_path(changelist.model, name)[-1]
    has_time = isinstance(field, models.DateTimeField)
    parts = [changelist.params.get(f"{name}__{p}") for p in ("year", "month", "day")]
    year, month, day = (int(part) if part else None for part in parts)
    queryset = changelist.queryset

    def link(**lookups):
        return changelist.get_query_string(
            {f"{name}__{part}": value for part, value in lookups.items()},
            [f"{name}__"],
        )

    def dates(kind):
        method = queryset.datetimes if has_time else queryset.dates
        return method(name, kind)

    def text(value, style):
        return capfirst(formats.date_format(value, style))

    chosen = year is not None
    if not chosen:
        # Skip levels that offer only one choice.
        ends = queryset.aggregate(first=models.Min(name), last=models.Max(name))
        first, last = ends["first"], ends["last"]
        if first is None:
            return None
        if has_time and timezone.is_aware(first):
            first, last = timezone.localtime(first), timezone.localtime(last)
        if first.year == last.year:
            year = first.year
            if first.month == last.month:
                month = first.month

    trail = [{"label": _("All dates"), "url": link()}] if chosen else []
    if chosen and month:
        trail.append({"label": str(year), "url": link(year=year)})
    if chosen and day:
        trail.append(
            {
                "label": text(datetime.date(year, month, 1), "YEAR_MONTH_FORMAT"),
                "url": link(year=year, month=month),
            }
        )

    if day:
        current = text(datetime.date(year, month, day), "MONTH_DAY_FORMAT")
        choices = []
    elif month:
        current = text(datetime.date(year, month, 1), "YEAR_MONTH_FORMAT")
        choices = [
            {
                "label": text(value, "MONTH_DAY_FORMAT"),
                "url": link(year=year, month=month, day=value.day),
            }
            for value in dates("day")
        ]
    elif year:
        current = str(year)
        choices = [
            {
                "label": text(value, "YEAR_MONTH_FORMAT"),
                "url": link(year=year, month=value.month),
            }
            for value in dates("month")
        ]
    else:
        current = None
        choices = [
            {"label": str(value.year), "url": link(year=value.year)}
            for value in dates("year")
        ]
    return {
        "label": capfirst(field.verbose_name),
        "trail": trail,
        "current": current if chosen else None,
        "choices": choices,
    }
