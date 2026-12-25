"""
For our own templates. Projects may use ``{% form %}``. The others aren't meant for
them, and may change.
"""

from django import template
from django.contrib import messages
from django.urls import reverse

from .. import compat, icons, live
from ..replacing import dress_up, replace_widgets

register = template.Library()


@register.simple_tag(takes_context=True)
def model_url(context, name, *args):
    """The address of one of this model's pages: ``{% model_url "import" %}``."""
    opts = context["opts"]
    return reverse(
        f"admin:{opts.app_label}_{opts.model_name}_{name}",
        args=[compat.quote(arg) for arg in args],
        current_app=getattr(context["request"], "current_app", None),
    )


@register.simple_tag(takes_context=True)
def fill_page(context):
    """
    What ``backroom/base.html`` needs, for a page that isn't ours. What its view passed
    stays, but not what a context processor happens to call the same.
    """
    request = getattr(context, "request", None) or context.get("request")
    page = getattr(request, "backroom_page", None) or context.get("backroom_page")
    if "backroom_version" in context or not page or not request:
        return ""
    processors = getattr(context, "_processors_index", None)
    given = set()
    for index, layer in enumerate(context.dicts):
        if index not in (0, processors):
            given.update(layer)
    framework, extra = page
    ours = framework.context(request, **extra)
    context.dicts[-1].update({k: v for k, v in ours.items() if k not in given})
    return ""


@register.simple_tag(takes_context=True)
def home_part(context, part, index):
    return live.draw_part(context["request"], part, index)


@register.simple_tag
def icon(name):
    """``{% icon "plus" %}`` draws it. Put text or a label next to it."""
    return icons.draw(name)


# Kinds of messages, from the most serious. A project may name them otherwise.
KINDS = [
    (messages.ERROR, "error", "circle-alert"),
    (messages.WARNING, "warning", "triangle-alert"),
    (messages.SUCCESS, "success", "circle-check"),
    (0, "info", "info"),
]


@register.filter
def message_kind(message):
    return next(kind for level, kind, _ in KINDS if message.level >= level)


@register.filter
def message_icon(message):
    return next(name for level, _, name in KINDS if message.level >= level)


@register.simple_tag
def own_widgets(form):
    """Show a form with our widgets, also when a package made it."""
    replace_widgets(form)
    return ""


@register.inclusion_tag("backroom/_form.html")
def form(form):
    """``{% form form %}`` draws the fields of any form the way our own pages do."""
    dress_up(form)
    return {"form": form}


@register.simple_tag
def project_media(media):
    """The scripts of a form that a project extended."""
    return compat.third_party_media(media)[0]


@register.simple_tag
def second_steps(user):
    """
    How someone can take the second step of django-otp: whether they have a device, and
    whether one of them has to send something first.
    """
    from django_otp import devices_for_user

    devices = list(devices_for_user(user))
    return {
        "exist": bool(devices),
        "ask_first": any(device.is_interactive() for device in devices),
    }


@register.filter
def attribute(obj, name):
    value = getattr(obj, name, "")
    return value() if callable(value) else value
