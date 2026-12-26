---
name: django-backroom
description: Use when working on a Django project that has, or is getting, django-backroom ("backroom" in INSTALLED_APPS or the requirements, a BACKROOM setting, site_urls(), backroom.W001 to W009 warnings), and when someone asks to build a new admin, back office or internal tool with Backroom, or to replace, modernise, restyle or extend the Django admin with it. Covers starting a new project, with patterns for roles, several clients, approval steps and nested content, moving over from django.contrib.admin or django-unfold, comparing the two, building with options such as status_labels, row_details, row_actions, object_actions, conditional_fields and lazy inlines, branding, templates, Turbo and Stimulus, third-party admin packages, upgrades, and things that don't work.
---

# django-backroom

Backroom serves a project's existing `ModelAdmin` classes with its own pages. It isn't
django-unfold, Jazzmin or Grappelli: there is no `ModelAdmin` to import from it, and Django
admin templates don't apply. **Don't guess option names. Read the file for the job first.**

## Pick the job

Read the file that fits. If the request has several parts, take one file for each part. Each says
what else to open, and when.

| Job | Read |
| --- | --- |
| Build a new project, or solve something larger: roles, several clients, steps of a status, nested content, millions of rows | `jobs/start.md` |
| Move a project from Django's admin or django-unfold | `jobs/move.md` |
| Check that nothing was lost, after a move or an upgrade | `jobs/check.md` |
| Add labels, filters, opening rows, tabs, buttons, inlines, a home page, live updates | `jobs/recipes.md` |
| Colours, logo, menu, own styles | `jobs/brand.md` |
| Add something to a page with a template | `jobs/templates.md` |
| Parts that load or change by themselves, own scripts | `jobs/turbo.md` |
| A new version of Backroom, Django or Python | `jobs/upgrade.md` |
| Something doesn't work, or a test fails after the move | `jobs/troubleshoot.md` |
| A third-party package that touches the admin | `jobs/packages.md` |

To look up a name:

| | |
| --- | --- |
| A `ModelAdmin` or inline option, a hook | `docs/reference/modeladmin.md` |
| `BACKROOM = {...}` | `docs/reference/settings.md` |
| An `AdminSite` of the project's own | `docs/reference/adminsite.md` |
| A check such as `backroom.W004` | `docs/reference/checks.md` |
| A complete project to learn from | `docs/examples/index.md` |
| Anything else | search `docs/`, which is the documentation of the installed version |

`docs/` is beside this file. In a checkout of Backroom's own repository, it's the `docs/`
folder at the top.

## Always

- **Prefer, in this order:** a plain `ModelAdmin` option, one of Backroom's attributes, a
  setting, a hook such as `get_list_links()`, a page of your own, a promised template block.
- **Don't copy a whole template of ours, and don't import what `docs/reference/python.md`
  doesn't list.** Both change without notice.
- **Permissions are the project's.** `admin_view()` only checks that someone may use the admin.
  Every page, action and frame you add checks who may see or change that object.
- **When you're done,** run `python manage.py check` and the project's tests, and look at the page
  in a browser as someone with few permissions, in light and dark. Report what you didn't test.
