"""
The boxes of django-autocomplete-light, drawn as ours.

Its own need the jQuery and Select2 of Django's admin, which our pages don't have. The
project's widget stays what it is, with its choices, address and values. Only how it's
drawn is ours, and the script asks the package's view as the package's script would.

The package isn't imported here. A form that uses it already has.
"""

import copy
import json

from django import forms

PACKAGE = "dal_select2"


def is_light(widget):
    return any(cls.__name__ == "Select2WidgetMixin" for cls in type(widget).__mro__)


def is_plain(widget):
    """Whether the project left alone what we'd replace."""
    classes = type(widget).__mro__
    place = next(
        place
        for place, cls in enumerate(classes)
        if cls.__module__.partition(".")[0].startswith(PACKAGE)
    )
    ours = ("autocomplete_function", "get_context", "render", "template_name")
    return (
        all(
            getattr(type(widget), name, None) is getattr(classes[place], name, None)
            for name in ours
        )
        and not any(map(has_own_scripts, classes[:place]))
        and all(
            isinstance(one, str)
            or getattr(one, "type", "") in ("field", "const", "self")
            for one in getattr(widget, "forward", None) or ()
        )
    )


def has_own_scripts(cls):
    # Django gives every class a "media" that puts together those of its Media classes.
    media = vars(cls).get("media")
    written = getattr(getattr(media, "fget", media), "__module__", "")
    return "Media" in vars(cls) or (
        media is not None and written != forms.widgets.__name__
    )


def make_for(widget):
    """What makes our version of a widget, or None if it isn't one of these."""
    return adopt if is_light(widget) and is_plain(widget) else None


class LightMixin:
    template_name = "backroom/widgets/autocomplete.html"
    media = forms.Media()

    def render(self, name, value, attrs=None, renderer=None, **kwargs):
        # Without the package's own additions for its script.
        return forms.Widget.render(self, name, value, attrs, renderer)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        attrs = context["widget"]["attrs"]
        context["url"] = attrs.pop("data-autocomplete-light-url", "")
        source = {"forward": [describe(one) for one in self.forward]}
        if attrs.pop("data-tags", None):
            source["tags"] = True
        for sign in ("data-html", "data-result-html"):
            if attrs.pop(sign, None) is not None:
                source["html"] = True
        context["source"] = json.dumps(source)
        for key in [key for key in attrs if key.startswith("data-autocomplete-light")]:
            del attrs[key]
        context["multiple"] = attrs.pop("multiple", False)
        # The attributes go on the search box, which may stay empty.
        if attrs.pop("required", False):
            attrs["aria-required"] = "true"
        if not self.allow_multiple_selected:
            options = [
                o for _g, group, _i in context["widget"]["optgroups"] for o in group
            ]
            if all(str(option["value"]) for option in options):
                empty = self.create_option(name, "", "", not options, 0)
                context["widget"]["optgroups"].insert(0, (None, [empty], 0))
        return context


def describe(one):
    return {"type": "field", "src": one} if isinstance(one, str) else one.to_dict()


def adopt(old):
    new = copy.deepcopy(old)
    if new.url is None and not new.build_attrs({}).get("data-tags"):
        # A short list. The browser's own box shows it.
        kind = forms.SelectMultiple if new.allow_multiple_selected else forms.Select
        return kind(new.attrs, new.choices)
    new.__class__ = type(type(old).__name__, (LightMixin, type(old)), {})
    return new
