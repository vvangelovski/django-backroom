"""
Maps for GeoDjango fields. They replace the ones Django draws with a script from
another site, on a plain ``ModelAdmin`` as well as a ``GISModelAdmin``.

GeoDjango needs system libraries, so nothing here imports it. A project that has
geometry fields has already done so.
"""

import json
import re
import sys

from django import forms
from django.utils.translation import gettext as _

from . import conf

__all__ = ["MapInput"]

# The coordinates of web maps, longitude and latitude in degrees.
WGS84 = 4326

# "53.54, 9.98", the way people copy a latitude and longitude from a map.
POSITION = re.compile(r"(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)")
# Characters. Whatever is longer is a shape, and looking through it would take a while.
LONGEST_POSITION = 100


def read_position(value):
    text = str(value).strip()
    return POSITION.fullmatch(text) if len(text) <= LONGEST_POSITION else None


class MapInput(forms.Textarea):
    """
    A map to draw on, above the same shape as text. The text is what's
    submitted: GeoJSON when it was drawn, and WKT is accepted as well.
    """

    template_name = "backroom/widgets/map.html"
    use_fieldset = True
    map_srid = WGS84
    geom_type = "GEOMETRY"
    max_geom_collections = None

    def __init__(self, attrs=None, *, geom_type=None, center=None, zoom=None):
        super().__init__(attrs)
        self.geom_type = (geom_type or self.geom_type).upper()
        self.center = center
        self.zoom = zoom
        self.is_read_only = False
        # What the object has now. See deserialize().
        self.stored = None

    @classmethod
    def from_django(cls, old):
        attrs = {
            name: value
            for name, value in old.attrs.items()
            if name not in ("base_layer", "geom_type", "map_srid", "display_raw")
            and not name.startswith("default_")
        }
        center = None
        if "default_lat" in old.attrs:
            center = [old.attrs["default_lat"], old.attrs["default_lon"]]
            # Django's own starting point says nothing about the project.
            if center == [type(old).default_lat, type(old).default_lon]:
                center = None
        new = cls(
            attrs,
            geom_type=old.attrs.get("geom_type"),
            center=center,
            zoom=old.attrs.get("default_zoom") if center else None,
        )
        new.max_geom_collections = getattr(old, "max_geom_collections", None)
        return new

    def format_value(self, value):
        if value is None or isinstance(value, str):
            return value
        if value.srid and value.srid > 0 and value.srid != WGS84:
            value = value.transform(WGS84, clone=True)
        return value.json if value.srid == WGS84 else value.ewkt

    def deserialize(self, value):
        """Called by GeoDjango's form field, for which None means invalid."""
        from django.contrib.gis.gdal import GDALException
        from django.contrib.gis.geos import GEOSException, GEOSGeometry, WKTWriter

        # Converting to degrees and back would move a shape that nobody touched, by less
        # than a millimetre, but each time. Then neighbours no longer share a border.
        if self.stored is not None and str(value) == self.format_value(self.stored):
            return self.stored.clone()
        limit = self.max_geom_collections
        options = {} if limit is None else {"max_geom_collections": limit}
        if pair := read_position(value):
            latitude, longitude = map(float, pair.groups())
            if abs(latitude) > 90 or abs(longitude) > 180:
                return None
            value = f"SRID={WGS84};POINT ({longitude} {latitude})"
        try:
            geometry = GEOSGeometry(value, **options)
            if self.geom_type == f"MULTI{geometry.geom_type.upper()}":
                geometry = self.make_multiple(geometry)
            # The database would refuse these, with an error that nobody expects.
            if not geometry.valid and "Too few points" in geometry.valid_reason:
                return None
            if geometry.hasz and not (self.stored is not None and self.stored.hasz):
                # Django has no maps for fields with heights, so this one hasn't any.
                geometry = GEOSGeometry(WKTWriter(dim=2).write(geometry), geometry.srid)
            return geometry
        except (GDALException, GEOSException, TypeError, ValueError):
            return None

    def make_multiple(self, geometry):
        """One area, where the field holds several."""
        from django.contrib.gis import geos

        cls = getattr(geos, f"Multi{geometry.geom_type}")
        return cls(geometry, srid=geometry.srid)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        attrs = context["widget"]["attrs"]
        # The browser can't point at a box that's folded away.
        if attrs.pop("required", False):
            attrs["aria-required"] = "true"
        attrs["rows"] = 3
        if self.is_read_only:
            attrs["readonly"] = True
        settings = conf.get("MAP")
        context.update(
            geom_type=self.geom_type,
            is_point=self.geom_type == "POINT",
            is_read_only=self.is_read_only,
            map_options=json.dumps(
                {
                    "tiles": settings.get("tiles", conf.TILES),
                    "attribution": settings.get("attribution", conf.ATTRIBUTION),
                    "center": self.center or settings.get("center", [20, 0]),
                    "zoom": self.zoom or settings.get("zoom", 2),
                    "maxZoom": settings.get("max_zoom", 19),
                }
            ),
        )
        return context


def make_for(widget):
    """How to replace one of Django's maps. A project's own subclass is kept."""
    django_widgets = sys.modules.get("django.contrib.gis.forms.widgets")
    if django_widgets and type(widget) in (
        django_widgets.OpenLayersWidget,
        django_widgets.OSMWidget,
    ):
        return MapInput.from_django
    return None


def explain(field):
    """Say what's wrong with a shape in words, unless the project does so itself."""
    django_fields = sys.modules["django.contrib.gis.forms.fields"]
    usual = django_fields.GeometryField.default_error_messages
    for code, text in {
        "required": _("There’s nothing on the map yet."),
        "invalid_geom": _(
            "This couldn’t be read as a place or a shape, or it has too few corners."
        ),
    }.items():
        if field.error_messages.get(code) == usual[code]:
            field.error_messages[code] = text


def render_read_only(model_field, value):
    """A map that can't be changed, or None if this isn't a geometry."""
    fields = sys.modules.get("django.contrib.gis.db.models.fields")
    if not fields or not isinstance(model_field, fields.GeometryField) or not value:
        return None
    widget = MapInput(geom_type=model_field.geom_type)
    widget.is_read_only = True
    return widget.render("", value, {"aria-label": model_field.verbose_name})
