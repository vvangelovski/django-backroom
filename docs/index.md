# Backroom

Keep your `admin.py`, and change the admin that your team works in. Backroom calls the permissions,
forms and save hooks of the {class}`~django.contrib.admin.ModelAdmin` classes you have, and shows them
with pages of its own.

- **[Check my project](guides/moving-over.md#install):** install it, and see which pages would change
  before you change any address.
- **[Compare the same shop](examples/shop.md)** in both admins. It takes a few minutes.
- **[What stays with Django?](guides/moving-over.md#pages-with-templates-of-your-own)** Pages whose
  templates you replaced, until you move them.

Starting something new? The [tutorial](tutorial.md) builds a small admin from nothing.

![The home page of the example shop, with figures, charts and a table](_static/screenshots/home.webp)

Once it's [installed](guides/moving-over.md#install), this is the line that changes in `urls.py`:

```python
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site)),  # was: admin.site.urls
]
```

[Going back](guides/going-back.md) is that line again. What people saved in the meantime stays saved.

Backroom is built on [Turbo](https://turbo.hotwired.dev) and
[Stimulus](https://stimulus.hotwired.dev). Its pages use no Django admin templates, no Django admin
JavaScript and no jQuery, so an upgrade of Django has less to break.
[How it works](project/how-it-works.md) explains why, and what can still break.

:::{admonition} This is a beta
Install it with `pip install django-backroom`, then follow [the steps](guides/moving-over.md#install).
Names of settings, template blocks and CSS classes can still change before 0.1.0.

If your team uses the admin a lot, first
[serve it beside Django's admin](guides/moving-over.md#try-it-beside-djangos-admin), in staging before
production. Both write to the same database, and what guards the first address has to guard the second.
:::

Everything in the pictures comes from [the example projects](examples/index.md) in the repository.

## Where to start

- **What do I get?** [What it has over Django's admin](features.md), side by side.
- **Want to see it first?** [Run an example](examples/index.md), such as the shop. It takes a few
  minutes.
- **New to it?** The [tutorial](tutorial.md) builds a small admin from nothing.
- **Have a project already?** [Moving over](guides/moving-over.md) has the steps, and
  what doesn't carry over. [From django-unfold](guides/from-unfold.md), there's one step more.
- **Building something new?** [The examples](examples/index.md) show how an admin with several
  roles, clients or levels fits together, and [An app for everyone](guides/apps.md) what to change
  if it isn't only for staff.
- **Working with a coding agent?** The package brings
  [skills](guides/coding-agents.md) for starting, moving, customising and upgrading.
- **Looking something up?** [Settings](reference/settings.md) and
  [`ModelAdmin` options](reference/modeladmin.md) list everything.

## Words we use

These pages use a few words in the same way throughout:

**The list, the form**
: The two pages of a model. Django's code calls them the *change list*, and the *add* and
  *change* forms.

**An inline**
: The rows of a related model in a form, such as the lines of an order.

**A look-up**
: A box in a form that searches for a related object as you type.

**The search box**
: What Ctrl K opens. It searches the whole admin. The one above a list only searches that list.

**A row or object action**
: A button for one object, in the list or on its form. *Bulk actions* are Django's own, for all
  ticked rows.

**Left to Django**
: A page that Django's admin still draws, in its own look, because you replaced its template.

```{toctree}
:hidden:
:caption: Start here

features
tutorial
guides/moving-over
guides/going-back
guides/from-unfold
guides/coding-agents
```

```{toctree}
:hidden:
:caption: Example projects

examples/index
examples/shop
examples/helpdesk
examples/rentals
examples/courses
examples/parks
examples/coldchain
examples/maps
```

```{toctree}
:hidden:
:caption: Pages of the admin

guides/lists
guides/forms
guides/inlines
guides/pictures
guides/actions
guides/home-page
guides/search
guides/maps
```

```{toctree}
:hidden:
:caption: Live updates

guides/live
guides/instant-updates
guides/progress
```

```{toctree}
:hidden:
:caption: Recipes

guides/price-lists
guides/exports
guides/pdf
guides/notes
guides/long-jobs
```

```{toctree}
:hidden:
:caption: Make it yours

guides/look
guides/styling
guides/templates
guides/templates-and-scripts
guides/apps
guides/jquery
guides/turbo
```

```{toctree}
:hidden:
:caption: Running it

guides/deploying
guides/access
guides/packages
guides/older-django
guides/reusable-apps
guides/using-it
```

```{toctree}
:hidden:
:caption: Reference

reference/settings
reference/modeladmin
reference/adminsite
reference/widgets
reference/python
reference/checks
reference/audit
```

```{toctree}
:hidden:
:caption: Project

project/how-it-works
project/speed
project/contributing
project/changelog
project/plan
```
