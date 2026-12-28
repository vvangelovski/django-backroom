# Moving over from Django's admin

Your `admin.py` stays as it is. Once Backroom is installed, one line in `urls.py` changes, and
[going back](going-back.md) is that line again. If a coding agent does it for you, [give it the skill](coding-agents.md) that comes with the package.

Is your admin on django-unfold? Then [start here](from-unfold.md): your classes go back to Django's first.

You need Django 2.2 or newer, and Python 3.8 or newer. So you can move over first and
upgrade Django later, with the same `admin.py`. Versions of Django before 5.2 are supported
as far as we can: [what that means, and what's missing there](older-django.md).

## What to check first

| Your project has | Check this first |
| --- | --- |
| Plain `ModelAdmin` classes and forms | Run `check` and [the list of pages](#list-every-page). Then compare one save in both admins, as somebody with ordinary permissions |
| Templates for one app or model | [Which pages stay with Django](#pages-with-templates-of-your-own). Look at the list, the form and the form in a pop-up one by one: they can differ |
| Templates or styles for the whole admin | [They don't apply](#templates-for-the-whole-admin). Set [your colours and logo](look.md) in Backroom |
| Scripts or widgets of your own | [Whether they need jQuery](jquery.md) |
| Classes from django-unfold | [The guide for that](from-unfold.md). Changing the address isn't enough |
| Django before 5.2 | [What's missing there](older-django.md) |
| Packages that extend the admin | [Which ones we test, and in which version](packages.md) |

## Install

1. Install the package `django-backroom`, however your project does that. With pip, it's
   `pip install django-backroom`. In a list of requirements, name the exact version,
   `django-backroom==0.1.0b10`: it's a beta, and names can still change before
   0.1.0. The [changelog](../project/changelog.md) lists them.
2. Add `"backroom"` to `INSTALLED_APPS`. Its place only matters if
   you [extend our templates](templates.md) from an app, which then has to come first, or if
   something in your project counts on the order of the apps. Then put it last. Keep `"django.contrib.admin"`, which holds your
   registrations and the change log.
3. Run `python manage.py check`. Warnings starting with `backroom.` name your
   customisations that need a look, such as [templates](#pages-with-templates-of-your-own). Then run
   `python manage.py backroom_audit`, which lists [who would draw each page](#list-every-page). Both
   work before you change any address.
4. Run `python manage.py migrate`. There are two small tables, for
   [who has what open](live.md) and the [progress](progress.md) of long jobs. Until they're there,
   only those parts are missing.
5. List secrets with an ordinary name, such as a JSON field with passwords in it, in
   [`secret_fields`](access.md#secrets). When two people change the same thing, Backroom shows one of
   them the other's value.
6. When you deploy, run `python manage.py collectstatic` as usual. Without it,
   projects with hashed static files get a server error on every page. You won't see
   that while `DEBUG` is on.
7. If your site sends a content security policy, compare it with
   [what Backroom needs](deploying.md#content-security-policy).

## Try it beside Django's admin

**If your team uses the admin a lot, do this before you switch,** in staging first and then in production.
Both admins work with the same data and permissions, so people can do their real work in the new one
and go back to the old one at any time. Checks and tests don't find everything: a script of a
package's that no longer runs only shows when someone uses it.

> **Both addresses write to the same database, so guard both.** If a proxy rule, middleware or a
> second login step protects `/admin/` by its path, it doesn't protect
> `/new-admin/`. Extend it before you share the new address. List secrets with an ordinary name in
> [`secret_fields`](access.md#secrets), too.

```python
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", admin.site.urls),
    path("new-admin/", site_urls(admin.site, name="new_admin")),
]
```

`name` tells the two apart, for {func}`~django.urls.reverse`. Only give one to Backroom. Django's
admin has to keep its own name, `admin`, or the links between its pages break.

In [the example shop](../examples/shop.md) it's the other way round: `/admin/` is Backroom there, and
Django's admin is at `/django-admin/`.

[A script in the package](coding-agents.md#check-that-nothing-was-lost) compares the two for you. It
opens every model's pages in both, with different permissions, and lists what's different.

Before you switch, have someone do each of these in the new one:

- the tasks they do every day, from the first click to the last,
- everything that isn't a plain box: dragging rows, look-ups, lists of values, editors,
- each button, action and page that your project or a package adds,
- what `python manage.py check` warned about. W008 and W009 name boxes and scripts that need the
  [jQuery of Django's admin](jquery.md).

## List every page

Before you switch, and again after you upgrade Django or change a class that many others build on:

```console
$ python manage.py backroom_audit
Who draws each page, going by what's registered. This doesn't prove that a page works: open those that matter.

2 sites, 14 models, 70 pages: 67 Backroom's, 3 Django's.

Look at these (3)
  admin: shop.Order, form: Django's
    Backroom's page can't show admin/shop/order/change_form.html.
    Replace what that adds, or keep Django's page on purpose with django_pages = ['form'].
  admin: shop.Order, form in a pop-up: Backroom's
    Pop-ups are Backroom's, even if the form isn't. It leaves out admin/shop/order/change_form.html.
    Open it from another form. If something is missing, set django_pages = ['form'].
  partners: shop.Supplier, list: Backroom's
    It leaves out change_list_template, because django_pages is inherited from Base.
    Look at the page. Then set django_pages on the class itself: [] if nothing is missing, or ['list'] for Django's.
```

Below that are the pages that are up to your own code, those that are Django's by choice, and all the others. It opens no
page and reads no objects. [What it lists, and its JSON](../reference/audit.md)

In this example, the order's form is Django's and its pop-up is Backroom's. So open both, and check that
people can still use what your template adds. If they need it and Backroom's page doesn't have it, keep
Django's with `django_pages = ["form"]`, which goes for the pop-up too.
[What decides it](#pages-with-templates-of-your-own)

That the command ends without an error only means that the list is complete. Look at these yourself, because
it leaves them out: pages of your own, those of the site such as the log-in page, and the page that asks
before several rows are deleted.

Three tools, for three questions:

| When | Run | It says |
| --- | --- | --- |
| Always, also in CI | `python manage.py check` | What needs a look, as [warnings](../reference/checks.md) |
| Before you switch, and before and after an upgrade | `python manage.py backroom_audit` | Who draws each page. Keep the JSON and compare |
| Before you switch, on **a copy of the data** that you can throw away | [The script that compares](coding-agents.md#check-that-nothing-was-lost) | Whether both admins answer the same to different people. It opens the pages, so your code runs |

None of them proves that people can do their work. The list of tasks above does.

## Switch

This is the line that changes, once Backroom is installed:

```python
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site)),  # was: admin.site.urls
]
```

URL names stay the same, so `reverse("admin:shop_order_change", args=[1])` and
links in your own pages now lead to Backroom. A site of your own works the same
way: `site_urls(my_site)`.

**If a framework or package includes the admin URLs for you,** put your line above
its `include()`. Django uses the first address that matches.

Not sure it will stay? [Going back](going-back.md) is that one line again, and what people saved in Backroom
is still there. Read what to prepare before you switch.

## What carries over

- **Options:** every documented `ModelAdmin` and inline option except those listed
  below, and every `get_*` and `has_*_permission` hook.
- **Overridden views:** `changelist_view()`, `add_view()`, `change_view()`,
  `changeform_view()`, `delete_view()` and `history_view()`. Your code runs, and
  `super()` leads to Backroom's page. In the answer to `changelist_view()`,
  `context_data["cl"]` is there as usual. In `extra_context`, `title`, `subtitle`,
  `show_save`, `show_save_and_continue`, `show_save_and_add_another` and
  `show_delete` work. Other entries reach the template but nothing shows them.
  A `changelist_view()` that draws a page of its own, without `super()`, still does. It
  looks like that page did before.
- **A site of your own:** `login()`, `logout()`, `index()`, `app_index()`,
  `each_context()`, `has_permission()`, `admin_view()`, `get_urls()` and
  `final_catch_all_view`.
- **Pages from `get_urls()`,** on models and on sites. They keep their look if they
  extend `admin/base_site.html`. To match Backroom, extend `backroom/base.html`.
  [How to do it](templates-and-scripts.md#pages-of-your-own)
- **`Media`:** your stylesheets and scripts load. Open each form that has some, and look at the browser's
  console: "$ is not defined" means that the script [needs jQuery](jquery.md). List columns have Django's
  `field-<name>` and `column-<name>` classes, and form rows have `field-<name>`.
  Other class names and the surrounding HTML are different. For example, `.readonly` is
  [`.br-value`](styling.md#classes).
- **Packages that extend the admin,** such as django-import-export and django-reversion.
  [Which ones](packages.md)
- **Widgets you wrote.** Only Django's own classes are replaced. Your version of its box with two lists, or of
  its look-up by ID, does what you made it do and [looks like ours](../reference/widgets.md#widgets-of-your-own).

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

`admin/<app>/<model>/` counts too. A `delete_selected_confirmation_template` keeps the page that asks
before several rows are deleted. System check W004 lists these pages and the reasons.
The templates and methods can stay for as long as you serve Django's admin.

Move a page over by replacing what the template adds, often with
[a button](actions.md) or [a home page](home-page.md). Take care with conditions that you copy from a
template to Python: `{% if order.invoice.url %}` hides an error, such as an invoice that doesn't exist, and
`if order.invoice.url:` stops the page. If it takes a template,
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
have, and silences the check. This form is Django's in pop-ups too. All other
pop-ups are Backroom's, also for a form that's left to Django because of its template. Its buttons aren't there.

For a class that comes from a package, set it from your own `admin.py`:
`TreeAdmin.django_pages = ["form"]`. If dozens of classes share a base class, set it there
once. W004 names that class. If a class below it adds an option or a method from the table above, W004
says that the page leaves it out, until that class has its own `django_pages`.

On an `AdminSite`, `index_template`, `app_index_template`, `login_template` and
`password_change_template` leave those pages to Django too, and W004 lists them. There's
no `django_pages` there: to get Backroom's page, remove the attribute. If it comes from a
package's class, set it to `None` on a subclass. It's the same for one that's set on the site itself, as in
`admin.site.login_template = "..."`. Some packages for single sign-on do that, so their button stays.

## What doesn't

| Not supported | Instead |
| --- | --- |
| Your templates for the whole admin, such as `templates/admin/base_site.html` or `index.html` (check W003) | [Settings for the look](look.md), a [home page](home-page.md), or [extend our templates](templates.md) |
| Templates for the log-out page, and for closing a pop-up (check W002). `registration/logged_out.html` isn't used either | Nothing. Logging out leads to the log-in page |
| Views called by class, `admin.ModelAdmin.change_view(self, ...)` | `super().change_view(...)`. The first leads to Django's page |
| `template` on an inline, if the form is Backroom's. No check says so | The block `fields` in [our template for the form](templates.md#form), or `django_pages = ["form"]` |
| `save_on_top` | The buttons are always in sight, at the bottom of the window |
| Scripts that need `django.jQuery` or Django's admin HTML | [](jquery.md) |
| Scripts that look for the blank inline row, `__prefix__`, in the page | It's in a `<template>`. Listen to [`formset:added`](templates-and-scripts.md#scripts) instead |

Pages outside the admin aren't changed. If your site uses `django.contrib.auth.urls`,
its pages for changing and resetting a password borrow the look of Django's admin until
you add templates of your own, as before.

## Middleware

Backroom's pages go through your middleware as Django's do. Look at any that does one of these:

- **It acts on every `POST`,** for example to record what people do or to limit how often. Each open page sends a
  small one to `live/` [every few seconds](live.md#how-asking-works). Leave that address out.
- **It logs people in by itself,** by a header from a proxy or a token. Logging out has to lead
  somewhere that ends that login too, with `LOGOUT_REDIRECT_URL`. The
  [script that compares](coding-agents.md#check-that-nothing-was-lost) then can't be
  several people at once, and says that all is the same. Give it settings without that middleware.
- **It goes by the admin's path** or by the name of its log-in page. See
  [what guards the first address](#try-it-beside-djangos-admin).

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
  `url_parameters()`, `format_value()` and `label_and_url_for_value()`. If it has a template, `Media` or `get_context()` of its own,
  it stays as it is, and its button needs Django's scripts.

## What people will notice

- Numbers can be typed with a comma or a point, and scrolling doesn't change them.
- If someone else saved an object while it was open, saving asks before undoing
  their change. [How that works](forms.md#when-two-people-edit-the-same-object).
- A box whose stored value is no longer offered, be it one or several, shows it, and saving asks for another.
  Django's admin [loses it without a word](forms.md#choosing-related-objects).
- The *Documentation* link of `django.contrib.admindocs` isn't there. Its pages work, so you can add a
  link to [the menu](../reference/settings.md#sidebar).
- Before you take away your own access, the page asks you to confirm.
- Backroom is translated into German, Spanish, French, Dutch and Hebrew. In other languages, some
  of its text is in English. [You can add yours](../project/contributing.md#translations),
  or only in your project: copy one of our `django.po` files to a folder in `LOCALE_PATHS`, such as
  `locale/fi/LC_MESSAGES/`, translate it and run `compilemessages`.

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
- `context["errors"]` isn't the form's list of mistakes. Look for the message on the page, or at `context["form"].errors`.
- A form has no `id` such as `order_form` or `changelist-search`, so `response.forms["order_form"]` of
  django-webtest finds nothing. Pick the form by something in it:

  ```python
  form = next(f for f in response.forms.values() if "_save" in f.fields)
  ```
- Tests or scripts that treat the admin's views differently because they come from `django.contrib.admin` have
  to know `backroom` as well.
- The HTML differs. In lists, a line break follows the text of a cell, so look for the text
  and not for `>Text</a>`. The search box is an `<input type="search">`, and there are text
  boxes that belong to the menu.
- Where something isn't allowed, the status is 403 as before, but the page is ours and
  doesn't say "403 Forbidden".

## If something isn't right

| What you see | Look here |
| --- | --- |
| A page is still in Django's look, or lacks what you added | [The list of pages](#list-every-page) says who draws it, and why |
| Pages without styles, or a server error on each once `DEBUG` is off | [`collectstatic`](deploying.md) hasn't run |
| A pop-up stays blank | [The content security policy](deploying.md#content-security-policy) needs `'self'` for frames |
| A look-up or a script does nothing | Checks [W008 and W009](../reference/checks.md), then the browser's console. [What to do about jQuery](jquery.md) |
| You can't see who else has a form open | `migrate` hasn't run, or [SQLite needs a setting](live.md#sqlite) |
| You don't know if a save went through | [Look at the stored version](forms.md#a-save-that-cant-get-through) before you save again |

## Leaving Django's admin for good

Wait with this until you're sure that you won't [go back](going-back.md). Once nobody uses Django's admin any more, you can delete what only it used: templates in
`templates/admin/`, options such as `change_form_template` together with
`django_pages = []`, and scripts for its HTML. Keep `"django.contrib.admin"` in
`INSTALLED_APPS`.

Is yours an app for other people's projects? One `admin.py` can
[serve both admins](reusable-apps.md).
