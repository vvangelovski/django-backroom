# Moving over from Django's admin

Your `admin.py` stays as it is. What changes is one line in `urls.py`. If a coding agent
does it for you, [give it the skill](coding-agents.md) that comes with the package.

You need Django 2.2 or newer, and Python 3.8 or newer. So you can move over first and
upgrade Django later, with the same `admin.py`. Versions of Django before 5.2 are supported
as far as we can: [what that means, and what's missing there](#older-versions-of-django).

## Install

1. Install the package `django-backroom`, however your project does that. With pip, it's
   `pip install django-backroom`. In a list of requirements, name the exact version,
   `django-backroom==0.1.0b5`: it's a beta, and names can still change before
   0.1.0. The [changelog](../project/changelog.md) lists them.
2. Add `"backroom"` to `INSTALLED_APPS`. Its place only matters if
   you [extend our templates](templates.md) from an app, which then has to come first, or if
   something in your project counts on the order of the apps. Then put it last. Keep `"django.contrib.admin"`, which holds your
   registrations and the change log.
3. Run `python manage.py check`. Warnings starting with `backroom.` name your
   customisations that need a look, such as [templates](#pages-with-templates-of-your-own).
4. Run `python manage.py migrate`. There's one small table, for
   [who has what open](live.md). Until it's there, only that part is missing.
5. List secrets with an ordinary name, such as a JSON field with passwords in it, in
   [`secret_fields`](access.md#secrets). When two people change the same thing, Backroom shows one of
   them the other's value.
6. When you deploy, run `python manage.py collectstatic` as usual. Without it,
   projects with hashed static files get a server error on every page. You won't see
   that while `DEBUG` is on.
7. If your site sends a content security policy, compare it with
   [what Backroom needs](deploying.md#content-security-policy).

## Try it beside Django's admin

**If your team uses the admin a lot, do this before you switch,** in staging or in production.
Both admins work with the same data and permissions, so people can do their real work in the new one
and go back to the old one at any time. Checks and tests don't find everything: a script of a
package's that no longer runs only shows when someone uses it.

```python
from backroom import site_urls

urlpatterns = [
    path("admin/", admin.site.urls),
    path("new-admin/", site_urls(admin.site, name="new_admin")),
]
```

`name` tells the two apart, for {func}`~django.urls.reverse`. Only give one to Backroom. Django's
admin has to keep its own name, `admin`, or the links between its pages break.

> **Check what guards the first address.** If a proxy rule, middleware or a
> second login step protects `/admin/` by its path, it doesn't protect
> `/new-admin/`. The same is true for any second address, whoever serves it.

[A script in the package](coding-agents.md#check-that-nothing-was-lost) compares the two for you. It
opens every model's pages in both, with different permissions, and lists what's different.

Before you switch, have someone do each of these in the new one:

- the tasks they do every day, from the first click to the last,
- everything that isn't a plain box: dragging rows, look-ups, lists of values, editors,
- each button, action and page that your project or a package adds,
- what `python manage.py check` warned about. W008 and W009 name boxes and scripts that need the
  [jQuery of Django's admin](jquery.md).

## Switch

```python
urlpatterns = [
    path("admin/", site_urls(admin.site)),  # was: admin.site.urls
]
```

URL names stay the same, so `reverse("admin:shop_order_change", args=[1])` and
links in your own pages now lead to Backroom. A site of your own works the same
way: `site_urls(my_site)`.

**If a framework or package includes the admin URLs for you,** put your line above
its `include()`. Django uses the first address that matches.

## What carries over

- **Options:** every documented `ModelAdmin` and inline option except those listed
  below, and every `get_*` and `has_*_permission` hook.
- **Overridden views:** `changelist_view()`, `add_view()`, `change_view()`,
  `changeform_view()`, `delete_view()` and `history_view()`. Your code runs, and
  `super()` leads to Backroom's page. In the answer to `changelist_view()`,
  `context_data["cl"]` is there as usual. In `extra_context`, `title`,
  `show_save`, `show_save_and_continue`, `show_save_and_add_another` and
  `show_delete` work. Other entries reach the template but nothing shows them.
- **A site of your own:** `login()`, `logout()`, `index()`, `app_index()`,
  `each_context()`, `has_permission()`, `admin_view()`, `get_urls()` and
  `final_catch_all_view`.
- **Pages from `get_urls()`,** on models and on sites. They keep their look if they
  extend `admin/base_site.html`. To match Backroom, extend `backroom/base.html` and
  return a `TemplateResponse`. With `render()` the menu stays empty.
  [How to do it](templates-and-scripts.md#pages-of-your-own)
- **`Media`:** your stylesheets and scripts load. List columns have Django's
  `field-<name>` and `column-<name>` classes, and form rows have `field-<name>`.
  Other class names and the surrounding HTML are different. For example, `.readonly` is
  [`.br-value`](styling.md#classes).
- **Packages that extend the admin,** such as django-import-export and django-reversion.
  [Which ones](packages.md)
- **Widgets you wrote.** Only Django's own classes are replaced.

## Templates for the whole admin

**Read these before you switch:** `templates/admin/base_site.html`, `change_form.html`,
`delete_confirmation.html` and others directly in `templates/admin/`. Backroom doesn't use them, and doesn't leave those pages to Django either. So any warning, button
or script in them is gone. (Templates for one app or model are different: see
[below](#pages-with-templates-of-your-own).)

[Check W003](../reference/checks.md) names them, and the package if one brought them. It only
knows the names of Django's own templates. To see everything that packages bring, search the
installed ones for `templates/admin/`.

| The template had | Instead |
| --- | --- |
| A link beside *History*, in `change_form_object_tools.html` | [`get_object_links()`](../reference/modeladmin.md#links-and-buttons) |
| A warning on every page | [A template that extends ours](templates.md#every-page) |
| A warning about one object | Override `change_view()` or `delete_view()`, and call `messages.warning()` |

## Pages with templates of your own

Backroom can't show what you added to one of Django's admin templates. So that no
button or total disappears without a word, it leaves such a page to Django: people see
Django's own page, in Django's look and with your additions. All other pages are
Backroom's. This is decided for each model and each page, by any of these:

| Page | Left to Django if you have |
| --- | --- |
| `"list"` | `change_list_template`, or `admin/<app>/change_list.html` |
| `"form"` | `change_form_template`, `add_form_template`, `render_change_form()`, `get_inline_formsets()`, an `add_view()`, `change_view()` or `changeform_view()` that draws the page without `super()`, or `admin/<app>/change_form.html` or `submit_line.html` |
| `"delete"` | `delete_confirmation_template`, `render_delete_form()`, or `admin/<app>/delete_confirmation.html` |
| `"history"` | `object_history_template`, or `admin/<app>/object_history.html` |

`admin/<app>/<model>/` counts too. System check W004 lists these pages and the reasons.
The templates and methods can stay for as long as you serve Django's admin.

Move a page over by replacing what the template adds, often with
[a button](actions.md) or [a home page](home-page.md). If it takes a template,
[write one for our page](templates.md#if-you-had-templates-for-djangos-admin):
`backroom/shop/order/form.html` instead of `admin/shop/order/change_form.html`. As soon as
it's there, the old template no longer counts, and the page is ours. Django's templates for
the whole app stop counting for all its models with `backroom/shop/form.html`. An option such as
`change_form_template`, or a method in the table above, still counts, because it can do more than a template shows.

If you replaced the additions with something else, such as a button, or still have such an option or a
method, Backroom can't know that you're done. Say so with `django_pages`, which lists the pages
to leave to Django:

```python
class OrderAdmin(admin.ModelAdmin):
    change_form_template = "shop/order_form.html"  # for Django's admin
    object_actions = ["print_invoice"]  # the same button in Backroom
    django_pages = []  # nothing is left to Django
```

`django_pages = ["form"]` does the opposite: it keeps Django's form, for whatever reason you
have, and silences the check. Pop-ups always use Backroom's form.

For a class that comes from a package, set it from your own `admin.py`:
`TreeAdmin.django_pages = ["form"]`. If dozens of classes share a base class, set it there
once. W004 names that class.

On an `AdminSite`, `index_template`, `app_index_template`, `login_template` and
`password_change_template` leave those pages to Django too, and W004 lists them. There's
no `django_pages` there: to get Backroom's page, remove the attribute. If it comes from a
package's class, set it to `None` on a subclass.

## What doesn't

| Not supported | Instead |
| --- | --- |
| Your templates for the whole admin, such as `templates/admin/base_site.html` or `index.html` (check W003) | [Settings for the look](look.md), a [home page](home-page.md), or [extend our templates](templates.md) |
| Templates for the log-out page, and for closing a pop-up (check W002). `registration/logged_out.html` isn't used either | Nothing. Logging out leads to the log-in page |
| Views called by class, `admin.ModelAdmin.change_view(self, ...)` | `super().change_view(...)`. The first leads to Django's page |
| `save_on_top` | The buttons are always in sight, at the bottom of the window |
| Scripts that need `django.jQuery` or Django's admin HTML | [](jquery.md) |
| Scripts that look for the blank inline row, `__prefix__`, in the page | It's in a `<template>`. Listen to [`formset:added`](templates-and-scripts.md#scripts) instead |

Pages outside the admin aren't changed. If your site uses `django.contrib.auth.urls`,
its pages for changing and resetting a password borrow the look of Django's admin until
you add templates of your own, as before.

## Large tables and large objects

- **Tables with more than about 100,000 rows:** before people log in, name the models that
  [the search box](search.md) covers. Django's admin has no such box, so nobody has looked
  at how long it takes.
- **Your biggest object:** open the one with the most inline rows, and save it. Django
  refuses a form with more than
  {setting}`1,000 values <DATA_UPLOAD_MAX_NUMBER_FIELDS>`, here as in its own admin.

## Look at your bulk actions

An action runs for anyone who can see the list, unless it names a permission.
That includes people who may only view. This is Django's rule, not ours, but it is
easy to miss:

```python
@admin.action(description="Publish", permissions=["change"])
def publish(modeladmin, request, queryset): ...
```

Actions appear when rows are ticked. One that needs none, such as "Fetch everything", can't be
reached that way, least of all in an empty list. Give it a page of its own and
[a link above the list](../reference/modeladmin.md#links-and-buttons), or, if it's a
package's, a link to its page.

## Code that touches the admin while it runs

- **Something that sets `admin.site.urls` again,** such as a registry of plugins that rebuilds
  the addresses. With its old line, the first change of a plugin brings Django's admin back,
  and no check can see that. Search the whole project for `admin.site.urls`, and use
  `site_urls(admin.site)` in each place. Models that are registered later appear by themselves.
- **Your own admin pages.** Don't put `{{ media }}` of a `ModelAdmin` on one. It loads Django's
  scripts, which get in the way of ours. Use `{% form form %}`, which
  [brings what it needs](templates-and-scripts.md).
- **A subclass of `ForeignKeyRawIdWidget`** gets our look-up button, and keeps its own
  `url_parameters()` and `format_value()`. If it has a template, `Media` or `get_context()` of its own,
  it stays as it is, and its button needs Django's scripts.

## What people will notice

- Numbers can be typed with a comma or a point, and scrolling doesn't change them.
- If someone else saved an object while it was open, saving asks before undoing
  their change.
- Before you take away your own access, the page asks you to confirm.
- A file has to be chosen again when another field had a mistake. Browsers don't
  let a page keep it.
- Backroom is translated into German, Spanish, French and Hebrew. In other languages, some
  of its text is in English. [You can add yours](../project/contributing.md#translations).

## Your tests

URLs, status codes and form data are as before, with these differences:

- A form with a mistake answers 422, not 200.
- The context of a form page has `form`, and no `adminform` or `inline_admin_formsets`.
  Test inlines by what the page says, as in
  `assertContains(response, "Enter a number.", status_code=422)`. There's no
  `has_change_permission` either: look for the button that saves.
- The address of an [object action](actions.md) is
  `reverse("admin:shop_order_action", args=["object", "refund", order.pk])`. It takes a POST.
- A forged request for an action that isn't offered answers with a redirect and a message.
- A request to delete your own account needs `_lockout=1` too.
- The HTML differs. In lists, a line break follows the text of a cell, so look for the text
  and not for `>Text</a>`. The search box is an `<input type="search">`, and there are text
  boxes that belong to the menu.
- Where something isn't allowed, the status is 403 as before, but the page is ours and
  doesn't say "403 Forbidden".

## Leaving Django's admin for good

Once nobody uses Django's admin any more, you can delete what only it used: templates in
`templates/admin/`, options such as `change_form_template` together with
`django_pages = []`, and scripts for its HTML. Keep `"django.contrib.admin"` in
`INSTALLED_APPS`.

## Older versions of Django

Backroom runs on Django 2.2 and newer. For versions before 5.2, and for Python 3.8 and 3.9,
that's meant broadly:

- All our tests run on each of them, except for what's missing below.
- Django and Python no longer fix security problems in them, and we can't do that for them.
  Use them on the way to a newer version, not as a place to stay.
- A new feature may need a newer version. If keeping an old one would hold back the rest,
  we'll drop it.

What Django brought later is missing on the older ones:

- Before 5.2, `Script` doesn't exist, so `class Media` takes plain paths. Pages with a
  script of yours load in full.
- Before 5.1, `list_display` can't name a field of a related object, as in
  `"supplier__country"`, and users can't be added without a password.
- Before 5.1 with SQLite, [who has a form open](live.md#sqlite) isn't shown.
- Before 5.0, filters have no counts, and a few short texts that Django hadn't translated
  yet are in English.
- Before 4.2, there are no [instant updates](instant-updates.md). Pages ask every ten
  seconds instead.
- Before 3.2, `@admin.display` and `@admin.action` don't exist. Set
  `short_description` and the like on the function, as Django's documentation for your
  version says. Backroom reads both.
- Before 3.0, an object's history names changed fields as in the code, such as
  "unit_price", not by their label.

[Packages](packages.md#on-an-older-django) are also tested on Django 4.2, 3.2 and 2.2, in
older versions of their own. Maps are tested on 6.1 only.

## Reusable apps

One `admin.py` can serve both admins. Options such as `row_actions` and
`conditional_fields` are plain attributes that Django's admin ignores. Filters from
`backroom.filters` also work there through the address, but have no box to type in, so
its sidebar only shows "All".

Those filters have to be imported. If your app should also work where Backroom isn't
used, ask first:

```python
from django.apps import apps

if apps.is_installed("backroom"):
    from backroom.filters import DateRangeFilter

    created = ("created", DateRangeFilter)
else:
    created = "created"


class TicketAdmin(admin.ModelAdmin):
    list_filter = ["status", created]
```

The same goes for the app's tests: `site_urls()` raises
{exc}`~django.core.exceptions.ImproperlyConfigured` where `"backroom"` isn't installed.

`try: import` isn't enough, because it also succeeds where the package is installed but
not in `INSTALLED_APPS`. For `row_actions`, use Django's `@admin.action`. Only
`confirm` and `danger` need [Backroom's](actions.md).
