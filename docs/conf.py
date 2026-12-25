import os
from pathlib import Path

from docutils import nodes

project = "django-backroom"
author = "Vasil Vangelovski"
copyright = "2026, Vasil Vangelovski"
release = version = "0.1 beta"

extensions = ["myst_parser", "sphinx.ext.intersphinx", "sphinx_copybutton"]
myst_enable_extensions = ["attrs_inline", "colon_fence", "deflist"]
myst_heading_anchors = 3
exclude_patterns = ["_build"]

# Django's index of what can be linked to is kept here, so building the docs needs
# no network. `docs/django.inv` comes from
# https://docs.djangoproject.com/en/stable/_objects/ and can be replaced any time.
intersphinx_mapping = {
    "django": ("https://docs.djangoproject.com/en/stable/", "django.inv"),
}
nitpicky = True

# Django's own kinds of links, such as {setting}`INSTALLED_APPS`.
DJANGO_ROLES = ["setting"]

html_theme = "furo"
html_title = "Backroom"
# Where the pages are, for search engines. Read the Docs sets it.
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "")
html_static_path = ["_static"]
html_css_files = ["docs.css"]
html_js_files = [("docs.js", {"defer": "defer"})]
html_theme_options = {
    "light_css_variables": {
        "color-brand-primary": "#0b6157",
        "color-brand-content": "#0b6157",
    },
    "dark_css_variables": {
        "color-brand-primary": "#5fb8ac",
        "color-brand-content": "#5fb8ac",
    },
}


def add_still_pictures(app, doctree):
    """
    Beside each moving picture, put the still one that tests/e2e/animations.py made.
    docs.css shows one of the two, and docs.js adds a button to change that.
    """
    for image in list(doctree.findall(nodes.image)):
        name = Path(image["uri"])
        still = name.with_name(f"{name.stem}-still{name.suffix}")
        if not (Path(app.srcdir) / still).is_file():
            continue
        other = image.deepcopy()
        other["uri"] = still.as_posix()
        other["candidates"] = {"*": other["uri"]}
        # In a link to the picture, which Sphinx makes for one with a width, the button can't be pressed.
        image["classes"] += ["moving-picture", "no-scaled-link"]
        other["classes"] += ["still-picture", "no-scaled-link"]
        app.env.images.add_file(app.env.docname, other["uri"])
        image.parent.insert(image.parent.index(image) + 1, other)


def setup(app):
    app.connect("doctree-read", add_still_pictures)
    for role in DJANGO_ROLES:
        app.add_crossref_type(role, role)
