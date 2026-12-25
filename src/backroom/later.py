"""
Inlines whose rows load when someone opens them, with ``lazy = True``.

Until then the form has a hidden input that says so, and none of the inline's own. When
it comes back, that input means "nobody has seen these rows". They get a formset without
any, which has nothing to check, save or delete. An inline that's missing without that
input is still the mistake that Django takes it for.
"""

from django.http import Http404

from . import compat, conflicts
from .replacing import replace_widgets

# Hidden inputs, after the prefix of the inline. An underscore, like Django's own.
CLOSED = "_closed"
OPENED = "_opened"
# The parameter that asks for one: in the frame it's for, or with the rest of the page.
PARAMETER = "_inline"


def frame_id(prefix):
    return f"inline-{prefix}"


def asked_for(request):
    """The prefix of the inline that a frame of an open form wants, or None."""
    prefix = request.GET.get(PARAMETER)
    if prefix and request.META.get("HTTP_TURBO_FRAME") == frame_id(prefix):
        return prefix
    return None


def sent_closed(request, inline, prefix):
    """How many rows the form said there were, or None if they're in it."""
    if not getattr(inline, "lazy", False):
        return None
    count = request.POST.get(f"{prefix}-{CLOSED}")
    if count is None:
        return None
    return int(count) if count.isdecimal() else 0


def may_wait(request, inline, prefix, obj):
    return (
        getattr(inline, "lazy", False)
        and obj is not None
        and request.GET.get(PARAMETER) != prefix
        and f"{prefix}-page" not in request.GET
    )


def closed(formset_class, inline, kwargs, count=None):
    """
    A formset without the rows, which are there all the same. None if they had better be
    on the page from the start.
    """
    prefix = kwargs["prefix"]
    nothing = {f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"}
    formset = formset_class(**{**kwargs, "data": nothing, "files": {}})
    is_sent = count is not None
    if not is_sent:
        rows = formset.get_queryset()
        count = rows.count() if hasattr(rows, "db") else len(rows)
        # Then there's nothing to wait for, or someone has to add one.
        if not count or count < formset.min_num:
            return None
    # The page loads what the rows will need.
    blank = formset.empty_form
    replace_widgets(blank, inline)
    formset.closed_media = inline.media + blank.media
    if not is_sent and compat.third_party_media(formset.closed_media)[1]:
        # A script that looks for its fields once, when the page loads.
        return None
    formset.closed_count = count
    # Those rows were fine when they were saved, and "at least one" would fail here.
    formset._errors = []
    formset._non_form_errors = formset.error_class()
    return formset


def is_closed(formset):
    return getattr(formset, "closed_count", None) is not None


def add_opened(request, prefix, opened):
    """What an inline carried about its values comes with it, so put it with the rest."""
    if opened is not None:
        rows = conflicts.read(request.POST, f"{prefix}-{OPENED}")
        if rows is not None:
            opened[f"{prefix}-"] = rows


def address(request, prefix):
    query = request.GET.copy()
    query[PARAMETER] = prefix
    return f"?{query.urlencode()}"


def the_one(formsets):
    if not formsets:
        raise Http404
    return formsets[0]
