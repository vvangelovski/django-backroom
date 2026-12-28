# System checks

Run with `python manage.py check`, and by themselves with `runserver` and `migrate`.

They only name what needs a look. For every page of every model, there's [a list](audit.md).

## Warnings

`backroom.W001`
: `BACKROOM` has a setting with an unknown name.

`backroom.W002`
: A `ModelAdmin` or `AdminSite` sets a template that has no effect, such as
  `popup_response_template` or `logout_template`.

`backroom.W003`
: Your project or a package has its own version of one of Django's templates for the whole
  admin, such as `admin/base_site.html`. Backroom doesn't use it, so read it for warnings and
  buttons that people would miss. If it comes from a package, its name follows. More than four from the same package
  are only counted.
  [What to use instead](../guides/templates.md#without-a-template)

`backroom.W004`
: A page is Django's own, because of a template or method of yours that Backroom's page
  can't show. The message names it. Or a page is Backroom's and leaves something out, because
  `django_pages` is inherited from a base class that doesn't know about it.
  Even if a form is left to Django, its pop-up is Backroom's, unless you ask for Django's with
  `django_pages = ["form"]`.
  [How to move the page over](../guides/moving-over.md#pages-with-templates-of-your-own)

`backroom.W005`
: `ICONS`, a link in `SIDEBAR` or `icon` on a `ModelAdmin` names an icon that Backroom
  doesn't have. The hint lists the ones it does.
  [How to use another](../guides/look.md#icons)

`backroom.W006`
: `LIVE` is `"stream"`, but something it needs is missing. That's either PostgreSQL as the default
  database with psycopg 3, or `LIVE_REDIS` with the package `redis`, and Django 4.2 or newer.
  Pages ask every ten seconds instead. If the package is installed and only fails to load, the hint
  says why. [Guide](../guides/instant-updates.md)

`backroom.W008`
: A form has a box whose scripts need the jQuery of Django's admin, which Backroom's pages don't
  load. Without its script, a box may send only part of what it holds, and saving loses the rest. The boxes of
  [django-autocomplete-light](../guides/packages.md#boxes-that-search) are fine.

`backroom.W009`
: A script of the project or of a package uses `django.jQuery`, and nothing on the page brings it. It
  stops there. See [](../guides/jquery.md). Only scripts in your static files are looked at.

W008 and W009 don't find everything. They miss the boxes in `Meta.widgets` of a form without `Meta.model`, and
the scripts in `class Media` of a form, rather than of its `ModelAdmin` or a widget. Open each form that has
scripts, and look at the browser's console.

## Errors

`backroom.E001`
: `ACCENT` isn't a colour written as `#rrggbb`.

`backroom.E002`
: `SIDEBAR` names a model that isn't installed.

`backroom.E003`
: A link in `SIDEBAR` has no `label` or no `url`.

`backroom.E004`
: `conditional_fields` isn't a dictionary of dictionaries.

`backroom.E005`
: An inline's `ordering_field` isn't in its `fields`.

`backroom.E006`
: An inline has both `ordering_field` and `per_page`.

`backroom.E007`
: `row_actions` or `object_actions` names a method that doesn't exist.

`backroom.E008`
: `LIVE` isn't `"poll"`, `"stream"` or `False`.

`backroom.E009`
: `ENVIRONMENT` or `status_labels` has a colour that doesn't exist.

`backroom.E010`
: Another engine in `TEMPLATES`, such as Jinja2, comes first and takes Backroom's templates for its own.
  Every page would fail. [What to change](../guides/deploying.md#with-jinja2)

`backroom.E011`
: `gallery`, `picture_fields` or `thumbnail` names something that doesn't exist, or can't be what it
  says. [Guide](../guides/pictures.md)

`backroom.E012`
: [`SIDEBAR_TOOLS`](settings.md#sidebar_tools) has something that isn't one of the tools.

`backroom.E013`
: `page_labels` names something that isn't on our pages. [What it can name](../guides/apps.md#words)

`backroom.E014`
: [`SIDEBAR_COLOR`](settings.md#sidebar_color) is neither `"accent"` nor a colour written as `#rrggbb`.

## Notes

`backroom.I001`
: A filter has a template of its own. Backroom only uses it if the filter's choices aren't
  ordinary links, or if "All" is the only one. [Guide](../guides/lists.md#filters)

## Without the ones you know

If you know about one and it's fine, for example because you still serve Django's admin
as well, add it to {setting}`SILENCED_SYSTEM_CHECKS`.
