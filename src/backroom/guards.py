"""
A project may check something of its own in ``changelist_view()`` or ``change_view()``, or
around one of them in ``get_urls()``. Addresses that Django doesn't have, such as a row's
details, ask those views as well: they run up to where the page itself would begin.
"""

import copy
from urllib.parse import urljoin, urlsplit

from django.contrib.messages.storage import default_storage
from django.http import QueryDict


class Passed(BaseException):
    """
    Nothing stood in the way. Not an ``Exception``, which a view may catch, and not a
    response, which it may want to add to.
    """


def reached(request):
    """Called where one of our pages, or Django's, takes over from the project's view."""
    if getattr(request, "_backroom_asks", False):
        raise Passed


def refusal(view, request, address, *args, quietly=False):
    """
    What ``view`` answers in place of its page at ``address``, or None if it would show
    that. It can raise ``PermissionDenied`` too. ``quietly``: nobody opened the page, so
    a message for them would turn up out of nowhere.
    """
    asking = copy.copy(request)
    asking._backroom_asks = True
    asking.path = asking.path_info = address
    # What was sent is for another view.
    asking.POST = QueryDict()
    if quietly:
        asking.GET = QueryDict()
        asking._messages = default_storage(asking)
    try:
        response = view(asking, *args)
    except Passed:
        return None
    if 300 <= response.status_code < 400:
        target = urlsplit(urljoin(address, response["Location"])).path
        # To the same page, with a filter to start with for example.
        return None if target == address else response
    return response if response.status_code >= 400 else None
