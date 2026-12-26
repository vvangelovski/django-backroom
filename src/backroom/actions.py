"""
Buttons for one object, on its row in the list or on its own page::

    class OrderAdmin(admin.ModelAdmin):
        row_actions = ["mark_shipped"]
        object_actions = ["mark_shipped", "refund"]

        @admin.action(description="Mark as shipped", permissions=["change"])
        def mark_shipped(self, request, obj): ...

        @action(description="Refund", confirm="Refund this order?")
        def refund(self, request, obj): ...

Return nothing to come back to the same page, or any response to go elsewhere.
Without ``permissions``, an action needs the change permission.
"""

import inspect
from dataclasses import dataclass
from typing import Any

from django.contrib.auth import get_permission_codename
from django.utils.http import urlencode

from . import changes, compat, conflicts

__all__ = ["action"]

# The object as the list showed it, in a row button's address.
SEEN = "_seen"


def action(
    *, description=None, permissions=None, confirm=None, danger=False, primary=False
):
    """
    Django's ``@admin.action``, plus a question to ask first, and a button that's red, or
    filled because it's the main one.
    """

    def decorate(function):
        if permissions is not None:
            function.allowed_permissions = permissions
        if description is not None:
            function.short_description = description
        function.confirm = confirm
        function.danger = danger
        function.primary = primary
        return function

    return decorate


@dataclass
class Button:
    name: str
    label: Any
    url: str
    confirm: str = ""
    danger: bool = False
    primary: bool = False


def is_allowed(model_admin, request, function, obj):
    """
    Check ``permissions`` as Django does for bulk actions: "refund" calls
    ``has_refund_permission()``. It's given the object if it accepts one, so it
    can also hide a button that makes no sense for this object.
    """
    for permission in getattr(function, "allowed_permissions", None) or ["change"]:
        check = getattr(model_admin, f"has_{permission}_permission", None)
        if check is None:
            codename = get_permission_codename(permission, model_admin.opts)
            allowed = request.user.has_perm(f"{model_admin.opts.app_label}.{codename}")
        elif len(inspect.signature(check).parameters) > 1:
            allowed = check(request, obj)
        else:
            allowed = check(request)
        if not allowed:
            return False
    return True


def label(function):
    name = function.__name__.replace("_", " ").capitalize()
    return getattr(function, "short_description", None) or name


def names(model_admin, place):
    """The methods listed for a place: row or object."""
    return list(getattr(model_admin, f"{place}_actions", None) or [])


def visible_fields(view):
    """The fields a user knows an object by: in the list, and in its form."""
    if not hasattr(view, "_visible_fields"):
        model_admin, request = view.model_admin, view.request
        columns = [n for n in model_admin.get_list_display(request) if type(n) is str]
        names = [*columns, *changes.flat(model_admin.get_fieldsets(request))]
        view._visible_fields = {
            name for name in names if not changes.is_secret_name(name, model_admin)
        }
    return view._visible_fields


def buttons(view, place, obj):
    """The buttons this user may use on this object. ``place``: row or object."""
    found = []
    seen = None
    for name in names(view.model_admin, place):
        function = getattr(view.model_admin, name)
        if not is_allowed(view.model_admin, view.request, function, obj):
            continue
        url = view.with_list_state(
            view.url("action", place, name, compat.quote(obj.pk))
        )
        if place == "row":
            seen = seen or conflicts.fingerprint(
                view.request.user, obj, visible_fields(view)
            )
            url += f"{'&' if '?' in url else '?'}{urlencode({SEEN: seen})}"
        found.append(
            Button(
                name=name,
                label=label(function),
                url=url,
                confirm=getattr(function, "confirm", None) or "",
                danger=getattr(function, "danger", False),
                primary=getattr(function, "primary", False),
            )
        )
    return found
