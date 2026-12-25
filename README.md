<h1 align="center">django-backroom</h1>

<p align="center">
  <strong>A modern Django admin built on Turbo and Stimulus.</strong><br>
  Keep your <code>admin.py</code>. Change one line. Get an admin people like to work in.
</p>

<p align="center">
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

<p align="center">
  <a href="docs/examples/index.md">Try the examples</a> ·
  <a href="docs/features.md">Compare with Django's admin</a> ·
  <a href="docs/guides/moving-over.md">Move your project</a> ·
  <a href="docs/guides/coding-agents.md">Skills for your agent</a> ·
  <a href="docs/index.md">Documentation</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/_static/screenshots/home-dark.webp">
  <img src="docs/_static/screenshots/home.webp" alt="The home page of the example shop, with figures, charts and a table">
</picture>

Add the app to your settings, and change one line in `urls.py`:

```python
from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site)),  # was: admin.site.urls
]
```

That's the switch. Backroom shows the `ModelAdmin` classes you already have, with pages of
its own. This is one `OrderAdmin`, in both:

| Django's admin | Backroom |
| --- | --- |
| ![A list of orders in Django's admin](docs/_static/screenshots/compare-django.webp) | ![The same list in Backroom, with coloured labels and a button on each open order](docs/_static/screenshots/compare-backroom.webp) |

> **This is a beta, 0.1.0b6.** Everything described here is built. Names of settings, template
> blocks and CSS classes can still change before 0.1.0. It runs on Django 2.2 to 6.1 and Python
> 3.8 or newer.
>
> **Does your team work in the admin all day?** Then don't switch in one go.
> [Serve Backroom beside Django's admin first](docs/guides/moving-over.md#try-it-beside-djangos-admin),
> in staging or production, and let people do their real work in it.

## Why Backroom

- **Switch with one line, and keep your `admin.py`.** There's no other class to inherit from.
  Run it beside Django's admin while you compare, and go back whenever you like.
- **Built to survive Django upgrades.** Backroom builds on the part of Django's admin that
  is a documented API, and replaces the part that isn't.
  [How that works](#why-upgrades-are-easier)
- **No jQuery, no Node.** The styles and scripts come ready to use in the package.
- **A modern look from one brand colour,** in light and dark, on a desk and on a phone.
- **As fast as Django's admin, with quicker look-ups on big tables.** Among a million
  products, finding one by typing took 131 ms instead of 258. Small tables won't notice.
  [All the measurements](docs/project/speed.md)

## Ships with skills for your coding agent

Claude Code, Codex, Cursor and the like haven't seen Backroom, and tend to guess. So the package
brings what they need to know: **skills for starting, moving, customising and upgrading,** and the
documentation of the version you installed. Tell your agent:

> Move our admin to Backroom. First read
> `backroom/.agents/skills/django-backroom/SKILL.md` in the installed package.

| You ask for | Your agent knows |
| --- | --- |
| **[A new project](docs/guides/coding-agents.md#start-a-new-project)** | What to ask you first, the order to build in, and patterns for roles, several clients, approval steps and nested content |
| **[Moving over](docs/guides/coding-agents.md#move-a-project-over)** | What to look for in your project first, what doesn't carry over, and what to put in its place |
| **[A check that nothing was lost](docs/guides/coding-agents.md#check-that-nothing-was-lost)** | A script that opens each model's pages in both admins, with four levels of permission, and lists the differences it finds |
| **[New features](docs/guides/coding-agents.md#build-with-it)** | The exact option for status labels, opening rows, tabs, buttons, dashboards and live updates |
| **[Your brand, your pages](docs/guides/coding-agents.md#build-with-it)** | Which styles and template blocks keep their names, so that the result survives upgrades |
| **[An upgrade](docs/guides/coding-agents.md#upgrade)** | What was renamed, where to look for it, and what to check afterwards |
| **[Help when it's stuck](docs/guides/coding-agents.md#when-something-doesnt-work)** | Dozens of symptoms with their cause and fix, and what to do about third-party packages |

It reads a short overview, and then only the file for the job. In our trials, agents with only
the skill to go by moved nine open source projects, among them django-helpdesk, MapIt and Taiga.
What they stumbled over went back into it.

## What you get without writing anything

### It warns you before you lose work

In Django's admin, the second person to save an order silently undoes what the first one did.
Backroom keeps both changes, and asks when they're to the same field. If your login runs out or
the connection breaks while you type, what you typed is still there.
[More](docs/guides/forms.md#when-two-people-edit-the-same-object)

![A message above the form says that someone changed the order lines](docs/_static/screenshots/conflict.webp)

### You see what others are doing

"Ana is editing this" on a form. A row that lights up when a colleague ships the order. No page
to reload, and nothing else to run. [More](docs/guides/live.md)

![Ana marks an order as shipped. In Ben's list, the same row turns to Shipped and lights up](docs/_static/screenshots/live-list-moving.webp)

### Ctrl K finds it

Type part of a name, on any page, and press Enter. [More](docs/guides/search.md)

![The search box over a list, with two products found](docs/_static/screenshots/search.webp)

### And also

- **History that can say what changed:** "Unit price: 4.50 → 5.20", and not only "Changed Unit
  price." One setting turns it on. [More](docs/guides/forms.md#history)
- **Maps for GeoDjango that people can use:** handles on the corners, boxes for latitude and
  longitude, and a map for those who may only look. [More](docs/guides/maps.md)

## What a line or two adds

These are plain attributes on the `ModelAdmin` you have. Django's admin ignores them.

```python
class OrderAdmin(admin.ModelAdmin):
    # A coloured label instead of a word.
    status_labels = {"status": {"open": "info", "shipped": "success"}}
    # An arrow on each row opens it, to look at the lines without leaving the list.
    row_details = ["shipper", OrderLineInline]
    # A button on each row, which calls your method.
    row_actions = ["mark_shipped"]
    # The reason is only asked for when there has to be one.
    conditional_fields = {"reason": {"status": ["refunded", "cancelled"]}}
```

![A list of orders with coloured labels. One order is open and shows its lines](docs/_static/screenshots/list-details.webp)

| | |
| --- | --- |
| **[Lists](docs/guides/lists.md)** | Filters for ranges, texts and several choices |
| **[Trees](docs/guides/lists.md#trees)** | Branches that open, and rows to drag, with django-treebeard or django-mptt |
| **[Forms](docs/guides/forms.md)** | Tabs that show where the mistakes are, and an editor for rich text |
| **[Inline rows](docs/guides/inlines.md)** | Drag them into order. Long lists come in pages, or load only when someone opens them |
| **[Pictures](docs/guides/pictures.md)** | Drop a whole folder, drag photos into order, and crop them in the form |
| **[Home page](docs/guides/home-page.md)** | Your figures and charts from one Python function, kept up to date |
| **[Long jobs](docs/guides/progress.md)** | An import says how far it is, on every page |
| **[Your templates](docs/guides/templates.md)** | Add to any page, for one model or all |
| **[Your own pages](docs/guides/turbo.md)** | Ten examples with Turbo and Stimulus, from notes under a form to a board with cards |

Photos are dropped, dragged into order and cropped right in the form:

![Three photos are dropped on a gallery and dragged into order. One is cut to a banner](docs/_static/screenshots/gallery-moving.webp)

A tree takes no code at all, and has *Undo*:

![An area is dragged from one park into another, and Undo brings it back](docs/_static/screenshots/tree-moving.webp)

The home page is a Python function. It can return figures and charts, or a part of your own, such as
this control room. What changes is redrawn while people look at it:

![The home page as a control room. A cold room gets too warm, and its tile turns red](docs/_static/screenshots/coldchain-moving.webp)

[Everything side by side with Django's admin](docs/features.md), and when Django's is the
better choice.

## Why upgrades are easier

Django's admin is really two things. One is **an API**: `ModelAdmin`, its options and its
methods. It's documented, and Django warns for two feature releases before it takes something
away. The other is **the pages**: templates, styles and scripts, which may change in any
release. Of the 50 admin templates in Django 4.2, 39 were different or gone by 6.1.

Most ways of changing how the admin looks, from your own `change_form.html` to a whole theme,
build on the pages. Backroom builds on the API and has its own pages:

```text
 your admin.py      the ModelAdmin classes you have, unchanged
      │
 Django's API       get_queryset(), get_form(), has_change_permission(), save_model() …
      │
 Backroom's views   call those methods in the order Django does
      │
 Backroom's pages   its own templates, widgets, styles and scripts
```

| What changes in Django | What it means for you |
| --- | --- |
| Admin templates, styles or scripts | Nothing. Backroom doesn't use them |
| Code inside the admin | You may need a new version of Backroom, but no new code |
| The `ModelAdmin` API itself | Your `admin.py` may need a change, as with Django's admin. The release notes say so ahead |

The tests run on every version from Django 2.2 to 6.1 and on the one Django is working on now.
One shop also went through all the released versions in a browser, with the same code and the
same database.

**What it can't promise.** If you use Django's admin just as it comes, upgrading is easy
already. Pages you leave to Django, and packages with admin templates of their own, still
depend on Django's pages. And a new version of Django can need a new version of Backroom first.
[How it works](docs/project/how-it-works.md) has the details.

## Does it work with real projects?

Nobody uses it in production yet. Until then, AI agents play the people who would. As
developers, they moved these four over completely with our documentation, and ran them with
Backroom as the only admin:

| Project | What had to change |
| --- | --- |
| [MDN's Local Library](https://github.com/mdn/django-locallibrary-tutorial) | 9 lines of settings, URLs and one test. Nothing in `admin.py` |
| [linkding](https://github.com/sissbruecker/linkding) | 4 lines of settings and URLs, 2 in `admin.py`, and the template of its own admin page |
| [Healthchecks](https://github.com/healthchecks/healthchecks) | Settings and URLs, permissions for its bulk actions, and the styles and templates it had changed |
| [django-helpdesk](https://github.com/django-helpdesk/django-helpdesk) | Settings and URLs. The rest of its changes were to try our extras |

As shop staff, they worked through the example shop in eleven roles, such as order entry at full
speed, a phone on bad Wi-Fi, and the keyboard only. We fix the serious problems they find after
each round.

**Packages:** we test 29 that extend the admin, such as import-export, simple-history,
reversion, guardian, allauth, taggit, constance, celery-beat, money, modeltranslation and otp.
[See the list](docs/guides/packages.md)

## Try it

### The example shop

You need Python 3.12 or newer and Git:

```sh
git clone https://github.com/vvangelovski/django-backroom.git
cd django-backroom
python -m venv .venv && source .venv/bin/activate
pip install -e . Pillow
python manage.py migrate
python manage.py seed_shop
python manage.py createsuperuser
python manage.py runserver
```

Open <http://localhost:8000/admin/>. The same shop in Django's admin is at
<http://localhost:8000/django-admin/>.
[What to try](docs/examples/shop.md#what-to-try), and [on Windows](docs/examples/index.md#set-up-once).

### Six more examples

Each is a whole project, filled by one command. All but the last have an account for each role:

| | |
| --- | --- |
| **[Help desk](docs/examples/helpdesk.md)** | Several clients in one admin, each seeing only their own tickets |
| **[Cold chain](docs/examples/coldchain.md)** | A live control room, alarms, trucks on a map, signed reports, millions of rows |
| **[Holiday rentals](docs/examples/rentals.md)** | Every kind of form field, bookings, and work on a phone |
| **[Online courses](docs/examples/courses.md)** | Content in four levels, dragged into order, with a review before it's public |
| **[Parks guide](docs/examples/parks.md)** | A tree, maps, photos and formatted text |
| **[Deliveries](docs/examples/maps.md)** | GeoDjango, and nothing else |

### Your own project

1. Install it: `pip install django-backroom`.
2. Add `"backroom"` to `INSTALLED_APPS`, and keep `"django.contrib.admin"`. It holds your
   registrations and the change log.
3. Serve it beside Django's admin, in `urls.py`:

   ```python
   from backroom import site_urls

   urlpatterns = [
       path("admin/", admin.site.urls),
       path("new-admin/", site_urls(admin.site, name="new_admin")),
   ]
   ```

4. Run `python manage.py migrate` and `python manage.py check`. The check names the templates of
   yours that need a look, and scripts that need the jQuery of Django's admin, which Backroom
   doesn't load.
5. If you use the admin a lot, keep both addresses for a while, in staging or production. Switch
   when people have done their usual work in the new one.

**What to look at first:** templates and scripts you wrote for Django's admin don't apply to
Backroom's pages. If you replaced the template of a model's page, that page stays with Django
until you move it, so nothing disappears without a word. Templates for the whole admin, such as
`base_site.html`, are dropped. [Moving over](docs/guides/moving-over.md) has all the steps.

## Documentation

| | |
| --- | --- |
| [Tutorial](docs/tutorial.md) | A small admin from nothing, in fifteen minutes |
| [Moving over](docs/guides/moving-over.md) | The steps for an existing project, what carries over and what doesn't |
| [`ModelAdmin` options](docs/reference/modeladmin.md) and [settings](docs/reference/settings.md) | To look something up |
| [Changelog](docs/project/changelog.md) | What to change when you update |
| [All guides](docs/index.md) | Lists, forms, maps, deploying and the rest |
| [Working on Backroom](docs/project/contributing.md) | Tests, styles and translations |

## Licence

[MIT](LICENSE). What Backroom ships from others, such as Turbo and Stimulus, keeps
[its own licence](src/backroom/static/backroom/vendor/README.md).
