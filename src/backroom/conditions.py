"""
Fields that only appear when other fields have certain values::

    class OrderAdmin(admin.ModelAdmin):
        conditional_fields = {"reason": {"status": ["returned", "refunded"]}}

All the named fields must match. ``forms.js`` applies the same rules in the browser.
"""

from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models import QuerySet


def as_text(value):
    """How a value reads in a form, so both sides compare the same thing."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, models.Model):
        return str(value.pk)
    return str(getattr(value, "value", value))


def rules_for(admin, name):
    rule = (getattr(admin, "conditional_fields", None) or {}).get(name)
    if not rule:
        return {}
    return {
        source: [
            as_text(value)
            for value in (
                values if isinstance(values, (list, tuple, set)) else [values]
            )
        ]
        for source, values in rule.items()
    }


def current_values(form, name):
    if name in form.fields:
        value = form[name].value()
        # Several choices: any of them can match.
        if isinstance(value, (list, tuple, set, QuerySet)):
            return [as_text(item) for item in value]
        return [as_text(value)]
    # Shown read-only, so it can't change while the page is open.
    return [as_text(getattr(form.instance, name, None))]


def is_met(form, name, wanted):
    return any(value in wanted for value in current_values(form, name))


def matches(form, rules):
    return all(is_met(form, name, wanted) for name, wanted in rules.items())


def browser_rules(form, rules):
    """The rules the browser has to watch, by input name. None if always hidden."""
    watched = {}
    for name, wanted in rules.items():
        if name in form.fields:
            watched[form.add_prefix(name)] = wanted
        elif not is_met(form, name, wanted):
            return None
    return watched


def drop_hidden(form, admin):
    """
    Leave fields the user couldn't see out of a submitted form, so what's stored
    stays as it was. A new object still needs its required fields; those report
    an error, which makes them visible.
    """
    adding = form.instance._state.adding
    form.dropped_fields = {}
    if getattr(admin, "conditions_in_browser_only", False):
        return
    for name in list(form.fields):
        rules = rules_for(admin, name)
        if not rules or matches(form, rules):
            continue
        field = form.fields[name]
        try:
            has_default = form.instance._meta.get_field(name).has_default()
        except FieldDoesNotExist:
            has_default = False
        if not adding or not field.required or has_default:
            form.dropped_fields[name] = form.fields.pop(name)


def restore_hidden(form):
    """Put those fields back to show the form again, where they may be needed."""
    form.fields.update(getattr(form, "dropped_fields", {}))
