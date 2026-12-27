# How it works

Django's admin is two things. One is an API: `ModelAdmin`, `AdminSite`, and the options
and methods on them. It's documented, and Django's
{doc}`promise of stability <django:misc/api-stability>` covers it: something documented
gives warnings for two feature releases before it goes. The other is the pages: views,
templates, styles and scripts, which can change in any release.

Backroom keeps the first and replaces the second. Its views call the `ModelAdmin`
methods, in the order Django does, and show the result with its own templates.

## What happens when someone saves

Take a change to an order. These are the steps, and whose code runs in each:

| Step | Whose code |
| --- | --- |
| Find the order, with `get_queryset()` | Your `ModelAdmin`, or Django's |
| May this person change it? `has_change_permission()` | Your `ModelAdmin`, or Django's |
| Build the form and the inlines, with `get_form()` and `get_formsets_with_inlines()` | Your `ModelAdmin`, or Django's |
| Swap Django's admin widgets for ours | Backroom |
| Check what was typed | Django's forms |
| Save, with `save_form()`, `save_model()` and `save_related()` | Your `ModelAdmin`, or Django's |
| Write the history, with `log_change()` | Your `ModelAdmin`, or Django's |
| Decide where to go next, with `response_change()` | Your `ModelAdmin`, or Django's |
| Show the page | Backroom |

A rule you put in one of those methods keeps working, because Backroom calls the method
instead of doing the work itself.

## Why upgrades are easier

A project that changes how Django's admin looks usually overrides its templates, adds
scripts that expect its HTML, or installs a theme that does both. All of that builds on
the pages. They change often: of the 50 admin templates in Django 4.2, 39 were different in 6.1. That
compares the files in `django/contrib/admin/templates` of 4.2.30 and 6.1.4 and counts any difference, so it says
how many there are to look through, not how many break. An override keeps the old copy, so it can miss what the new page
needs, or point at a block that isn't there any more.

Backroom has no such copy to fall behind. What it does share with Django comes in three
layers, from the steadiest to the least steady:

1. **The documented API.** Your `admin.py` depends on it too, whichever admin you use.
2. **Details that aren't documented,** such as how the admin keeps its list of models, or the
   class behind a list. Django may change these without a warning. All imports from the admin
   are in one file.
3. **Pages.** None, unless you leave a page to Django.

### One file knows Django's admin

Only `backroom/compat.py` may import from `django.contrib.admin`. The rest of Backroom asks
that file. If a new version of Django moves something, that's where the change goes.

These are real ones it takes care of:

- Django 5.0 began giving a filter a list of values, where it had been one value.
- Django 6.1 wraps the paths of styles and scripts in objects of its own.
- Before Django 3.2, each model had its own address for looking up related objects. Now the
  site has one.

A project that uses Backroom sees none of them.

### How we check

- `tests/test_isolation.py` fails if any other file of ours imports Django's admin, if one of
  our templates uses one of Django's, or if a script mentions jQuery.
- The Python tests run on every version from Django 2.2 to 6.1. [What runs when](../guides/older-django.md)
- They also run on Django's development version once a week, with the packages we support. What will break shows up there months before
  a release.
- `tests_upgrade/journey.sh` takes one shop through all the released versions in a browser.
  The code stays the same, and so does the database.

### What still depends on Django

- **Your `admin.py`.** If Django takes away an option you use, you have to change it, as you
  would with Django's admin.
- **Pages left to Django.** A page whose template you replaced stays with Django until you
  say it's moved, so your template can still break. `manage.py check` lists them as
  [`backroom.W004`](../reference/checks.md).
- **Packages** that bring admin templates of their own. Their pages follow Django's.
- **Backroom itself.** A new version of Django can need a change in `compat.py`, so look for a
  version of Backroom that names it before you upgrade.

If you use Django's admin just as it comes, with no templates or theme of your own, its
upgrades are easy already. Backroom is for those who want more than that and
don't want to pay for it at each upgrade.

## How `super()` finds our page

`site_urls()` copies your site and each `ModelAdmin`. The copies get a class that has
yours first and ours second, just before Django's. So `change_view()` in your class runs
as usual, and its `super().change_view()` arrives at our page. The originals aren't
touched, which is why Django's admin can serve the same site at another address.

## In the browser

[Turbo](https://turbo.hotwired.dev) turns links and forms into quick page changes, and
[Stimulus](https://stimulus.hotwired.dev) connects behaviour to elements. All pages are
rendered on the server. [Trix](https://trix-editor.org) is the text editor and
[Leaflet](https://leafletjs.com) draws maps, each loaded only where it's needed. All four
are included, [with their licences](https://github.com/vvangelovski/django-backroom/blob/main/src/backroom/static/backroom/vendor/README.md).
