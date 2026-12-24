---
name: django-backroom
description: Move a Django project from django.contrib.admin to django-backroom, or build admin pages with it. Use when a project has "backroom" in INSTALLED_APPS or its requirements, when someone asks to replace, modernise or restyle the Django admin with Backroom, or for its options such as conditional_fields, row_actions, object_actions, ordering_field, BACKROOM settings and backroom.filters.
---

# django-backroom

Backroom serves a project's existing `ModelAdmin` classes with its own pages. It isn't
django-unfold, Jazzmin or Grappelli: there is no `ModelAdmin` to import from it, and Django
admin templates don't apply. **Don't guess option names. Read the page for the job first.**

The documentation is in `docs/` beside this file. In a checkout of Backroom's repository
it's the `docs/` folder at the top.

| Job | Read |
| --- | --- |
| Move a project over | `docs/guides/moving-over.md`, all of it |
| Deploy, static files, content security policy | `docs/guides/deploying.md` |
| Any `ModelAdmin` option or hook | `docs/reference/modeladmin.md` |
| An `AdminSite` of the project's own | `docs/reference/adminsite.md` |
| `BACKROOM = {...}` | `docs/reference/settings.md` |
| Update from an older version | `docs/project/changelog.md` |
| A check such as `backroom.W004` | `docs/reference/checks.md` |
| Filters, coloured labels, rows that open, editing in lists | `docs/guides/lists.md` |
| Tabs, conditional fields, rich text | `docs/guides/forms.md` |
| Inlines: dragging, many rows, rows that load when opened (`lazy`) | `docs/guides/inlines.md` |
| Buttons for one object | `docs/guides/actions.md` |
| Dashboard, charts | `docs/guides/home-page.md` |
| Logo, colours, sidebar, CSS classes | `docs/guides/look.md` |
| Adding to our pages: every template and block, for one model or all | `docs/guides/templates.md` |
| Styles: every variable and promised class, with examples | `docs/guides/styling.md` |
| Pages of your own, JavaScript | `docs/guides/templates-and-scripts.md` |
| Parts that load later, notes under a form, editing a cell, previews, boards, with Turbo and Stimulus | `docs/guides/turbo.md` |
| Who else is editing, lists that update themselves | `docs/guides/live.md` |
| The same within a second, with ASGI and PostgreSQL or Redis | `docs/guides/instant-updates.md` |
| How far an import or other long work is | `docs/guides/progress.md` |
| Maps | `docs/guides/maps.md` |
| import-export, simple-history, reversion, guardian, sortable, constance, celery-beat, hijack, impersonate, allauth, dj-stripe, pghistory, money, modeltranslation, otp, solo, two-factor-auth, waffle, mptt, treebeard, rangefilter, nested-inline, polymorphic, grappelli, sitetree | `docs/guides/packages.md` |

## Moving a project over

1. **Take stock before changing anything.** Search the project for:
   - `templates/admin/` and `*_template =` on admin classes. **Read the ones directly in
     `templates/admin/`:** they're dropped without a fallback, with any warning or button
   - secrets, such as API tokens: models named by one, and fields without a telling name
   - what adds a second step to logging in
   - `get_urls`, `changelist_view`, `change_view` and `each_context` overrides
   - `django.jQuery`, `class Media`, and CSS that names Django admin's HTML
   - `admin.site.urls`, `include()` of a package that brings the admin's addresses, and
     login routes or middleware that go by the admin's path
   - a content security policy, `X_FRAME_OPTIONS` and hashed static files
   - third-party packages with an admin of their own: read each one's `admin.py`, and look for
     `templates/admin/` in the installed ones. W003 only knows Django's own names
   - tables with more than 100,000 rows. Set `SEARCH` before anyone logs in

   Run the project's tests and keep the result.
2. **Install:** add `"backroom"` to `INSTALLED_APPS` and keep `"django.contrib.admin"`.
   Run `manage.py migrate` and `manage.py check`. Each `backroom.` warning is something to decide on.
3. **Switch** the line in `urls.py` to `site_urls(admin.site)`. Don't rewrite `admin.py`
   for this. If people should compare first, serve it at a second address, and check that
   whatever protects the first one also protects the second. **Run the project's tests now,**
   before you move any page, and log in with a password only if there's a second step.
4. **Replace what doesn't carry over.** A page W004 names still works, in Django's look.
   Start with these and with the project's own templates in W003, before changing any
   fields. Replace what a page's template adds, with an option or a template of ours
   (`docs/guides/templates.md`), then set `django_pages = []` on that class. Never set
   it just to silence the check: buttons or totals would disappear.
5. **Compare with Django's admin** (below), then report what changed, what is left to
   Django and what you didn't test.

Ask before removing the project's old templates, and before adding Backroom's extras. Moving
over needs neither. If you can't ask, leave both, and list in your report what could go.

Which pages to read depends on what you found. Most projects don't need all of `lists.md`,
`forms.md`, `packages.md` or `home-page.md`: search them.

### Comparing

Serve both admins at two addresses with copies of the same data, and check for every
registered model, as a superuser **and** as staff with few permissions:

- Same status codes for list, add, change, delete, history and a missing object.
- Same rows for each filter, search and sort order.
- Open and save an object without changing anything on both, then compare the databases.
- Each action, with its effect in the database.
- The object with the most inline rows: open and save it. Django refuses more than 1,000 values.
  `lazy` or `per_page` on the inline helps, but read what the guide says about `clean()` and totals.
- One search with Ctrl K as superuser, and the log for models it skipped.

Then use a browser with `DEBUG = False` and collected static files: one save, one pop-up, one
inline row, one of each page with the project's own CSS or JavaScript, and dark mode. The
console should be clean. Requests from a script don't show what JavaScript does.

## What goes wrong

- **Actions run for people who may only view**, as in Django, unless they have
  `permissions=["change"]`. Point these out.
- **Call `super().change_view(...)`**, not `ModelAdmin.change_view(self, ...)`, which leads
  to Django's page.
- **Pages of the project's own** extend `backroom/base.html` and return a
  `TemplateResponse`. With `render()` the menu is empty.
- **A refused form answers 422**, not 200. Tests that look for errors in a 200 need that. So
  do forms on pages of your own. Other reasons for a failing test are under "Your tests" in
  the guide. Change what the test looks for, not what it proves.
- **The history stores old and new values, and Ctrl K shows the names of records.** List
  fields that shouldn't be repeated and don't have a telling name in `secret_fields`,
  and personal data that the project deletes or anonymizes in `unrecorded_fields`. Then
  search as staff with few permissions, and look at what comes up.
- **A button to a page that already exists,** such as one that asks first, is a link from
  `get_object_links()`, not an `object_actions` method.
- **A form on a page of your own** is one line: `{% load backroom %}`, then `{% form form %}`.
  To arrange fields yourself, copy the structure under "Forms" in
  `docs/guides/templates-and-scripts.md` rather than guess from the class names.
- **A site class from a package** can bring a log-in template. Set it to `None` on a subclass,
  and say so if that takes away another way to log in.
- **Scripts:** pages change without a full load, so `DOMContentLoaded` runs once. Use a
  Stimulus controller, or `document` listeners. The blank inline row is in a `<template>`:
  listen for `formset:added`. The guide says how to mark a script as written for this.
- **CSS classes:** `field-<name>` and `column-<name>` are as in Django. Others aren't.
  `.readonly` is `.br-value`. Use `light-dark()` for colours.
- **`reverse("admin:...")` with two admins** needs `current_app=request.current_app`.
- **A reusable app** checks `apps.is_installed("backroom")` before it imports from
  `backroom`. The options are plain attributes, which Django's admin ignores.
- **`collectstatic`** is needed after installing. Without it, projects with hashed static
  files get a server error on every page once `DEBUG` is off.

### If the package comes as a file

An unreleased version isn't on PyPI. Put the wheel in `vendor/`, commit it, and name it where
the project lists its requirements: `./vendor/<file>.whl` for pip, or, for uv, `django-backroom`
as a dependency with this in `pyproject.toml`:

```toml
[tool.uv.sources]
django-backroom = { path = "vendor/<file>.whl" }
```

A `Dockerfile` has to copy `vendor/` before it installs. Say in your report that the file is
there and why.

## Building with it

Prefer, in this order: a plain `ModelAdmin` option, one of Backroom's attributes, a setting,
a hook such as `get_list_links()`, a page of your own, a promised template block
(`backroom/<app>/<model>/form.html`, see `docs/guides/templates.md`). Don't override whole templates of Backroom, or import from its undocumented modules: both change.

Before using an attribute, make sure that the installed version has it: read
`docs/reference/modeladmin.md`. Run `manage.py check` afterwards, and look at the page in a
browser.
