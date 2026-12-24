"""
What older versions of Django lack. Each part names the version that brought it, and
can go when that's the oldest one supported. For the admin, see ``compat.py``.
"""

import django
from django import forms
from django.core import exceptions, signing
from django.db import connections
from django.forms import BoundField
from django.templatetags import i18n
from django.utils import crypto, http

# Django 5.1

try:
    from django.contrib.auth.decorators import login_not_required
except ImportError:

    def login_not_required(view):
        return view


# Django 4.1


def open_connections():
    if django.VERSION >= (4, 1):
        return connections.all(initialized_only=True)
    return connections.all()


if not hasattr(BoundField, "use_fieldset"):
    # Our templates read it. Adding it to Django's own class leaves one way to ask, on
    # every version.
    IN_PARTS = (forms.RadioSelect, forms.CheckboxSelectMultiple, forms.MultiWidget)
    IN_PARTS += (forms.SelectDateWidget,)
    BoundField.use_fieldset = property(
        lambda self: getattr(
            self.field.widget, "use_fieldset", isinstance(self.field.widget, IN_PARTS)
        )
    )


# Django 3.2

BadRequest = getattr(exceptions, "BadRequest", exceptions.SuspiciousOperation)


def sign_object(salt, value):
    if django.VERSION >= (3, 2):
        return signing.Signer(salt=salt).sign_object(value, compress=True)
    return signing.dumps(value, salt=salt, compress=True)


def unsign_object(salt, text):
    if django.VERSION >= (3, 2):
        return signing.Signer(salt=salt).unsign_object(text)
    return signing.loads(text, salt=salt)


def page_numbers(paginator, number):
    """With "…" for those left out: the ends, and two on each side of this one."""
    # A paginator of the project's own may only have what Django's list asks for.
    if hasattr(paginator, "get_elided_page_range"):
        return paginator.get_elided_page_range(number, on_each_side=2, on_ends=1)
    last = paginator.num_pages
    if last <= 6:
        return range(1, last + 1)
    found = [n for n in range(1, last + 1) if n in (1, last) or abs(n - number) <= 2]
    if found[1] > 2:
        found.insert(1, "…")
    if found[-2] < last - 1:
        found.insert(-1, "…")
    return found


# Django 3.1


def digest(salt, text):
    """A keyed digest, in hexadecimal."""
    options = {"algorithm": "sha256"} if django.VERSION >= (3, 1) else {}
    return crypto.salted_hmac(salt, text, **options).hexdigest()


if "translate" not in i18n.register.tags:
    # Our templates use the names that Django's documentation does.
    class NewEndTag:
        """A parser that takes the new name of the end tag for the old one."""

        def __init__(self, parser):
            self.parser = parser

        def __getattr__(self, name):
            return getattr(self.parser, name)

        def next_token(self):
            token = self.parser.next_token()
            if token.contents == "endblocktranslate":
                token.contents = "endblocktrans"
            return token

    i18n.register.tag("translate", i18n.do_translate)
    i18n.register.tag(
        "blocktranslate",
        lambda parser, token: i18n.do_block_translate(NewEndTag(parser), token),
    )


# Django 3.0

try:
    from asgiref.sync import sync_to_async
except ImportError:
    # Django brings it since then. Only instant updates use it, which need more anyway.
    sync_to_async = None

if hasattr(http, "url_has_allowed_host_and_scheme"):
    url_has_allowed_host_and_scheme = http.url_has_allowed_host_and_scheme
else:
    url_has_allowed_host_and_scheme = http.is_safe_url


def is_asgi(request):
    try:
        from django.core.handlers.asgi import ASGIRequest
    except ImportError:
        return False
    return isinstance(request, ASGIRequest)


__all__ = [
    "BadRequest",
    "digest",
    "is_asgi",
    "login_not_required",
    "open_connections",
    "page_numbers",
    "sign_object",
    "sync_to_async",
    "unsign_object",
    "url_has_allowed_host_and_scheme",
]
