<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/_static/logo-dark.svg">
    <img alt="django-backroom" src="docs/_static/logo.svg" width="284" height="70">
  </picture>
</h1>

**Keep your `ModelAdmin` classes. Give your team an admin built for working together.**

Backroom is a modern Django admin built on Turbo and Stimulus. It shows the registrations you
already have with its own templates, widgets, styles and scripts. Your permissions, forms and save
hooks stay, and there's less Django admin frontend code to maintain across upgrades.

You can also [build a whole back office on it](docs/guides/apps.md), not only the admin.

<p>
  <a href="https://pypi.org/project/django-backroom/"><img alt="Version on PyPI" src="https://img.shields.io/pypi/v/django-backroom?include_prereleases&amp;label=PyPI"></a>
  <a href="https://pypi.org/project/django-backroom/"><img alt="Python 3.8 or newer" src="https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fvvangelovski%2Fdjango-backroom%2Fmain%2Fpyproject.toml&amp;label=Python"></a>
  <a href="docs/guides/moving-over.md"><img alt="Django 2.2 to 6.1" src="https://img.shields.io/badge/Django-2.2_to_6.1-blue"></a>
  <a href="https://github.com/vvangelovski/django-backroom/actions/workflows/ci.yml?query=branch%3Amain"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/vvangelovski/django-backroom/ci.yml?branch=main&amp;label=tests"></a>
  <a href="https://app.codecov.io/gh/vvangelovski/django-backroom"><img alt="Coverage" src="https://img.shields.io/codecov/c/github/vvangelovski/django-backroom?label=coverage"></a>
  <a href="https://github.com/vvangelovski/django-backroom/actions/workflows/security.yml?query=branch%3Amain"><img alt="CodeQL and other security scans" src="https://img.shields.io/github/actions/workflow/status/vvangelovski/django-backroom/security.yml?branch=main&amp;label=CodeQL%20and%20other%20scans"></a>
  <a href="https://django-backroom.readthedocs.io/"><img alt="Documentation" src="https://img.shields.io/readthedocs/django-backroom?label=docs"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <a href="https://docs.astral.sh/ruff/"><img alt="Checked with Ruff" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fastral-sh%2Fruff%2Fmain%2Fassets%2Fbadge%2Fv2.json"></a>
</p>

[Check your project](#check-your-project) · [Try the shop](#try-the-shop) · [Compare features](docs/features.md) · [Documentation](https://django-backroom.readthedocs.io/) · [Changelog](docs/project/changelog.md)

## One `OrderAdmin`, two admins

| Django's admin | Backroom |
| --- | --- |
| [![A list of orders in Django's admin](docs/_static/screenshots/compare-django.webp)](docs/_static/screenshots/compare-django.webp) | [![The same list in Backroom, with coloured labels and a button on each open order](docs/_static/screenshots/compare-backroom.webp)](docs/_static/screenshots/compare-backroom.webp) |

Both pages use the same data and [the shop's `OrderAdmin`](https://github.com/vvangelovski/django-backroom/blob/main/examples/shop/shop/admin.py).
The coloured labels and the buttons are options that the shop has set, `status_labels` and
`row_actions`. Django's admin ignores them. You can try Backroom before you add any.

> **This is a beta.** Names of settings, template blocks and CSS classes can still change before
> 0.1.0, so pin the version you try. It runs on Django 2.2 to 6.1 and Python 3.8 or newer. See
> [what older versions of Django lack](docs/guides/older-django.md) and
> [the packages we test](docs/guides/packages.md).

## Why Backroom

- **Switch with one line, and keep your `admin.py`.** Once it's installed, one line in `urls.py`
  changes. There's no other class to inherit from. Run it beside Django's admin while you compare,
  and [go back](docs/guides/going-back.md) if you like.
- **Built to survive Django upgrades.** Your `ModelAdmin` classes use a documented API. The admin's
  templates aren't part of it: of the 50 in Django 4.2, 39 had changed by 6.1. Backroom has its own.
  A new Django can still need [a new version of Backroom](docs/project/how-it-works.md#what-still-depends-on-django).
- **No jQuery, no Node.** The styles and scripts come ready to use in the package.
- **A modern look from one brand colour,** in light and dark, on a desk and on a phone.
- **About as fast as Django's admin, with quicker look-ups on big tables.** Among a million products,
  finding one by typing took 131 ms instead of 258, and searching the list 344 ms instead of 308.
  That's [time on the server](docs/project/speed.md), without the browser.

## When two people edit the same order

In Django's admin, the second one to save silently undoes what the first one did. Say Ana changes
the date an order is required, while Ben edits one of its lines. Ana saves first. When Ben saves,
Backroom keeps Ana's date. If both changed the same thing, nothing is saved yet: Ben sees what's
stored now, and decides whether to replace it.

![A message above the form says that someone changed the order lines](docs/_static/screenshots/conflict.webp)

This works by itself. It doesn't lock anything between checking and saving, so two saves at almost
the same instant can still overlap.
[How it works](docs/guides/forms.md#when-two-people-edit-the-same-object)

- **You see what others do.** Open lists and forms ask for changes every ten seconds, with nothing
  else to run. On SQLite, showing who has a form open needs [one setting](docs/guides/live.md#sqlite).
- **What you typed survives a login that runs out.** Log in again in another tab, come back and save.
  If the connection breaks during a save, it may have gone through: look at the stored version
  before you try again. [Interrupted saves](docs/guides/forms.md#a-save-that-cant-get-through)
- **More takes a line or two of Python.** [Labels and rows that open](docs/guides/lists.md),
  [buttons](docs/guides/actions.md), [fields that appear when needed](docs/guides/forms.md#fields-that-appear-when-needed)
  and [a home page](docs/guides/home-page.md) are options on the classes you have, or one function.

![Ana marks an order as shipped. In Ben's list, the same row turns to Shipped and lights up](docs/_static/screenshots/live-list-moving.webp)

## Check your project

Start in a development or staging copy. If your classes come from django-unfold,
[start here instead](docs/guides/from-unfold.md).

1. Install it: `python -m pip install django-backroom`.
2. Add `"backroom"` to `INSTALLED_APPS`. Keep `"django.contrib.admin"`, which holds your
   registrations and the change log.
3. Before you change any address, see which pages would be Backroom's and which would stay with
   Django:

   ```sh
   python manage.py check
   python manage.py backroom_audit
   ```

Say the list has your order form under Django and its pop-up under Backroom. Then open both, once
Backroom has an address, and check that people can still use what you added. If that matters and
Backroom's page doesn't have it, [keep Django's](docs/guides/moving-over.md#pages-with-templates-of-your-own).
Templates for the whole admin, such as `admin/base_site.html`, don't apply to Backroom's pages.

[The list](docs/reference/audit.md) goes by what's registered. It opens no page and doesn't prove
that one works. Pages of your own, the log-in page and the page that asks before a bulk delete
aren't in it.

### Try both side by side

Run `python manage.py migrate`, which adds two small tables. Then give Backroom a second address, in
staging first.

> **Both addresses write to the same database.** If a proxy, middleware or a second login step
> guards `/admin/` by its path, extend it to the new address before you share that. List secrets with
> an ordinary name in [`secret_fields`](docs/guides/access.md#secrets).

```python
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    # ...your other addresses
    path("admin/", admin.site.urls),
    path("new-admin/", site_urls(admin.site, name="new_admin")),
]
```

Open the same object at both, as somebody with ordinary permissions. Look something up, make a
mistake and correct it, save a row of an inline, and see in Django's admin that it's right.
[All the steps](docs/guides/moving-over.md), and
[what deploying needs](docs/guides/deploying.md), such as `collectstatic`.

### Switch when you're ready

After that, this is the line that changes. The second address can go:

```diff
-    path("admin/", admin.site.urls),
+    path("admin/", site_urls(admin.site)),
```

To go back, restore the line and restart. What people saved in Backroom stays saved.
[Going back](docs/guides/going-back.md) says what to prepare, and how to remove the package.

## Try the shop

To look around without touching your project, you need Git and Python 3.12 or newer. This is for
macOS and Linux. [On Windows](docs/examples/index.md#set-up-once), one line is different.

```sh
git clone https://github.com/vvangelovski/django-backroom.git
cd django-backroom
python -m venv .venv
source .venv/bin/activate
python -m pip install -e . Pillow
python manage.py migrate
python manage.py seed_shop
python manage.py createsuperuser
python manage.py runserver
```

Log in to both with the account you made: Backroom is at <http://localhost:8000/admin/>, and Django's
admin at <http://localhost:8000/django-admin/>.
[Compare one save](docs/examples/shop.md#compare-one-save), then
[edit an order as two people](docs/examples/shop.md#two-people-at-once).

[Six more examples](docs/examples/index.md) are whole projects, among them a help desk with several
clients, holiday rentals and a live control room:

![The home page as a control room. A cold room gets too warm, and its tile turns red](docs/_static/screenshots/coldchain-moving.webp)

## Ships with skills for your coding agent

Claude Code, Codex, Cursor and the like haven't seen Backroom, and tend to guess. So the package brings
[skills](docs/guides/coding-agents.md) for starting, moving, checking, customising and upgrading, and the
documentation of the version you installed. Tell your agent:

> Move our admin to Backroom. First read
> `backroom/.agents/skills/django-backroom/SKILL.md` in the installed package.

## How it fits

```text
 your admin.py      the ModelAdmin classes you have, unchanged
      │
 Django's API       get_queryset(), get_form(), has_change_permission(), save_model() …
      │
 Backroom's views   call those methods in the order Django does
      │
 Backroom's pages   its own templates, widgets, styles and scripts
```

Backroom owns the pages it draws, so a change to Django's admin templates, styles or scripts doesn't
reach them. Pages you leave to Django, and packages with admin templates of their own, still depend on
Django's. If you use Django's admin just as it comes, its upgrades are easy already.
[How it works](docs/project/how-it-works.md), and
[when Django's admin is the better choice](docs/features.md#when-djangos-admin-is-the-better-choice).

## Documentation

| | |
| --- | --- |
| [Tutorial](docs/tutorial.md) | A small admin from nothing, in fifteen minutes |
| [Moving over](docs/guides/moving-over.md) | The steps for an existing project, what carries over and what doesn't |
| [`ModelAdmin` options](docs/reference/modeladmin.md) and [settings](docs/reference/settings.md) | To look something up |
| [For the people using it](docs/guides/using-it.md) | A page to hand to your colleagues |
| [Changelog](docs/project/changelog.md) | What to change when you update |
| [All guides](docs/index.md) | Lists, forms, maps, deploying and the rest |
| [Working on Backroom](docs/project/contributing.md) | Tests, styles and translations |

**Something is different from Django's admin?**
[Open an issue](https://github.com/vvangelovski/django-backroom/issues) with your versions of Django
and Backroom, the smallest `ModelAdmin` that shows it, and what happens in each admin. Leave out private
data.

**Found a security hole?**
[Report it privately](https://github.com/vvangelovski/django-backroom/security/advisories/new), not in an issue.

## Licence

Backroom is under the [MIT licence](LICENSE). What it ships from others
[keeps its own](src/backroom/static/backroom/vendor/README.md):

- Turbo, Stimulus, Trix and the base styles of Tailwind CSS: MIT. Trix has DOMPurify inside, which we use under
  Apache-2.0, and Turbo has Idiomorph, which is under 0BSD.
- Leaflet, for the maps: BSD-2-Clause.
- The icons, from Lucide: ISC, and MIT for those that began in Feather.
- The typeface, Golos Text: SIL Open Font License 1.1.

All of them allow use in open source and in closed projects.
