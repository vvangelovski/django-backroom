"""
Icons from Lucide, which are drawn into the page: no font, and nothing to load.

``icons.json`` has the ones we ship. ``npm run icons`` makes it.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from django.utils.html import format_html
from django.utils.safestring import mark_safe

DEFAULT = "file-text"

# What a model is probably about, by a word in the name of its class.
WORDS = {
    "banknote": "payment payout refund transaction",
    "bell": "alert notification reminder",
    "book": "book",
    "briefcase": "job project",
    "building-2": "branch company office organisation organization publisher vendor",
    "calendar": "appointment booking event reservation",
    "calendar-clock": "crontab interval schedule",
    "chart-column": "metric report statistic",
    "circle-help": "faq question",
    "clipboard-list": "checklist form survey task todo",
    "clock": "clocked log logentry session shift",
    "credit-card": "card plan subscription",
    "factory": "manufacturer supplier",
    "file-text": "article document file page post story",
    "flag": "country language",
    "folder": "folder collection",
    "globe": "domain site website",
    "graduation-cap": "course lesson student",
    "image": "image photo picture",
    "key-round": "key permission token",
    "link": "link redirect url",
    "mail": "email letter mail newsletter",
    "map-pin": "address area city location place region",
    "message-square": "comment message review",
    "newspaper": "news",
    "package": "item product",
    "percent": "coupon discount promotion tax",
    "receipt": "invoice receipt",
    "server": "host machine server",
    "settings": "config configuration option preference setting",
    "shapes": "category genre kind type",
    "shopping-cart": "basket cart order purchase",
    "smartphone": "device",
    "store": "shop store",
    "sun": "solar",
    "tag": "keyword label tag topic",
    "ticket": "ticket",
    "toggle-right": "feature flag switch",
    "truck": "delivery shipment shipper shipping",
    "user": "account customer contact member patient person profile user",
    "users": "group team",
    "warehouse": "inventory stock warehouse",
}
BY_WORD = {word: icon for icon, words in WORDS.items() for word in words.split()}


@lru_cache(maxsize=None)
def shipped():
    path = Path(__file__).with_name("icons.json")
    return json.loads(path.read_text("utf-8"))


def is_known(icon):
    """Whether it's the name of an icon, or the shapes of one."""
    return isinstance(icon, str) and (icon in shipped() or icon.startswith("<"))


def guess(model):
    """The last word says most: an ``OrderStatus`` is a status, not an order."""
    words = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", model.__name__)
    for word in reversed(words):
        if icon := BY_WORD.get(word.lower()):
            return icon
    return DEFAULT


def for_model(model, model_admin, chosen):
    """
    What the project chose in its settings or on the class, for the model or else for
    its whole app. Without that, a guess.
    """
    chosen = {name.lower(): icon for name, icon in chosen.items()}
    opts = model._meta
    for icon in [
        chosen.get(f"{opts.app_label}.{opts.object_name}".lower()),
        getattr(model_admin, "icon", None),
        chosen.get(opts.app_label),
    ]:
        if is_known(icon):
            return icon
    return guess(model)


def draw(icon):
    """
    As HTML. It's only there for the eye, so there's always text next to it, or a label.
    Shapes come from the project's own settings.
    """
    shapes = shipped().get(icon) or (icon if is_known(icon) else shipped()[DEFAULT])
    return format_html(
        '<svg class="br-icon" viewBox="0 0 24 24" aria-hidden="true">{}</svg>',
        mark_safe(shapes),  # noqa: S308
    )
