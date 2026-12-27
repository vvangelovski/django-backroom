# Packages that extend the admin

Some packages add pages, buttons or fields to Django's admin. Backroom has pages of its own
for the most common ones, and the rest mostly work as they are. You change nothing.

## Works with

Each of these is tested with Backroom as the only admin, on Django 5.2 to 6.1 with the
version named here. The last column says where the package itself supports less than that.
[On an older Django](#on-an-older-django), an older version of the package does it.

| Package | Tested | Django and Python |
| --- | --- | --- |
| [django-admin-rangefilter](#other-packages) | 0.15 | |
| [django-admin-autocomplete-filter](#boxes-that-search) | 0.7 | **Not Django 6.1 yet** |
| [django-admin-sortable2](#pages-that-backroom-replaces) | 2.4 | Lists stay with Django |
| [django-allauth](#django-allauth) | 65.23 | |
| [django-autocomplete-light](#boxes-that-search) | 5.0 | 6.1 works in our tests, but isn't in its own list yet |
| [django-axes](#django-axes) | 9.1 | |
| [django-celery-beat](#django-celery-beat) | 2.9 | **Not Django 6.1 yet** |
| [django-celery-results](#fields-tokens-and-the-rest) | 2.6 | 6.0 and 6.1 work in our tests, but aren't in its own list yet |
| [django-constance](#django-constance) | 4.5 | |
| [django-countries](#fields-tokens-and-the-rest) | 9.1 | |
| [django-guardian](#pages-that-backroom-replaces) | 3.5 | 6.1 works in our tests, but isn't in its own list yet |
| [django-hijack](#django-hijack) | 3.7 | Version 3.8 needs Python 3.14, so older Pythons get 3.7 |
| [django-impersonate](#django-impersonate) | 1.9 | |
| [django-import-export](#pages-that-backroom-replaces) | 4.4 | 6.0 and 6.1 work in our tests, but aren't in its own list yet |
| [django-modeltranslation](#django-modeltranslation) | 0.20 | |
| [django-money](#django-money) | 3.6 | 6.0 and 6.1 work in our tests, but aren't in its own list yet |
| [django-mptt](lists.md#trees) | 0.25 | The tree, with rows to drag |
| [django-oauth-toolkit](#django-oauth-toolkit) | 3.4 | 6.1 works in our tests, but isn't in its own list yet |
| [django-ordered-model](#fields-tokens-and-the-rest) | 3.7 | Doesn't say which it supports. All work in our tests |
| [django-otp](#django-otp) | 1.8 | |
| [django-phonenumber-field](#fields-tokens-and-the-rest) | 9.1 | |
| [Django REST framework](#fields-tokens-and-the-rest)'s tokens | 3.18 | |
| [django-reversion](#pages-that-backroom-replaces) | 6.5 | Python 3.11 or later |
| [django-simple-history](#pages-that-backroom-replaces) | 3.13 | 6.1 works in our tests, but isn't in its own list yet |
| [django-solo](#django-solo) | 2.8 | Python 3.11 or later |
| [django-taggit](#django-taggit) | 7.0 | |
| [django-treebeard](lists.md#trees) | 7.0 | The tree, with rows to drag |
| [django-waffle](#django-waffle) | 6.0 | Python 3.11 or later |
| [djangorestframework-api-key](#fields-tokens-and-the-rest) | 3.1 | 6.0 and 6.1 work in our tests, but aren't in its own list yet |

[django-nested-inline](#other-packages) is the one we know of that keeps Django's form.

If a package breaks on your version of Django, look in the package's own issues first. Backroom
only adds the pages, and the package does the work behind them.

### On an older Django

All of them are also tested on Django 4.2, 3.2 and 2.2, each with an older version that
supports it. Name that version when you install it, because `pip` sometimes picks a newer
one that installs and then fails. The versions we tested:

| Package | Django 4.2 | Django 3.2 | Django 2.2 |
| --- | --- | --- | --- |
| django-admin-rangefilter | 0.15.0 | 0.15.0 | 0.15.0 |
| django-admin-autocomplete-filter | 0.7.1 | 0.7.1 | 0.6.1 |
| django-admin-sortable2 | 2.4 | 1.0.4 | 1.0.4 |
| django-allauth | 65.19.7 | 0.63.6 | 0.54.0 |
| django-autocomplete-light | 3.12.1 | 3.12.1 | 3.9.1 |
| django-axes | 8.3.1 | 7.0.2 | 5.27.0 |
| django-celery-beat | 2.9.0 | 2.9.0 | 2.2.1 |
| django-celery-results | 2.6.0 | 2.6.0 | 2.4.0 |
| django-constance | 4.5.0 | 3.1.0 | 2.9.1 |
| django-countries | 9.1.0 | 9.1.0 | 8.2.0 |
| django-guardian | 3.5.4 | 3.5.4 | 2.4.0 |
| django-hijack | 3.7.9 | 3.4.5 | 3.1.6 |
| django-impersonate | 1.9.5 | 1.9.5 | 1.9.5 |
| django-import-export | 4.4.8 | 3.3.9 | 2.7.1 |
| django-modeltranslation | 0.19.17 | 0.18.11 | 0.18.2 |
| django-money | 3.6.2 | 3.5.4 | 3.5.4 |
| django-mptt | 0.25.0 | 0.19.1 | 0.14.0 |
| django-oauth-toolkit | 3.4.2 | 2.4.0 | 2.3.0 |
| django-ordered-model | 3.7.4 | 3.7.4 | 3.7.4 |
| django-otp | 1.7.6 | 1.5.4 | 1.1.6 |
| django-phonenumber-field | 8.5.0 | 8.0.0 | 6.3.0 |
| django-reversion | 6.4.0 | 5.0.12 | 5.0.2 |
| django-simple-history | 3.12.0 | 3.6.0 | 3.0.0 |
| django-solo | 2.5.1 | 2.3.0 | 2.0.0 |
| django-taggit | 6.1.0 | 4.0.0 | 2.1.0 |
| django-treebeard | 4.8.0 | 4.7.1 | 4.5.1 |
| django-waffle | 5.0.0 | 4.2.0 | 2.7.0 |
| djangorestframework | 3.17.2 | 3.15.1 | 3.13.1 |
| djangorestframework-api-key | 3.1.0 | 3.1.0 | 3.1.0 |

Backroom's pages can't do more than the package behind them. With these older versions:

- **django-constance** before 4.4 keeps no history of the settings. Before version 4, once
  someone who may only look has opened the settings, they're locked for everyone until the
  server restarts. That's a mistake in the package, in Django's admin too.
- **django-import-export** before 4 exports from the list at once, with the kind of file
  chosen next to the action. The export page has no choice of columns.
- **django-simple-history** before 3.7 lists who changed something and when, but not what.
  In version 3.0, you need the permission to change an object to see its history.
- **django-celery-beat** 2.2 names crontabs as numbers, not in words.
- **django-oauth-toolkit** before 3 shows whole tokens, and has no action to revoke them.
- **django-taggit** before 5 can't merge tags.

## Pages that Backroom replaces

| Package | In Backroom |
| --- | --- |
| [django-import-export](https://django-import-export.readthedocs.io/) | **Import** and **Export** above the list, the export action, and **Save and export** on the form. An import shows what will change before anything is stored |
| [django-simple-history](https://django-simple-history.readthedocs.io/) | **History** lists what changed from version to version. Open one to look at it or bring it back |
| [django-reversion](https://django-reversion.readthedocs.io/) | **History** in the same way, and **Recover deleted** above the list, unless the class has a list template of its own. [Actions](actions.md) are recorded too. If the form is left to Django, so are the pages that bring a version back. Deleting still says that it can't be undone |
| [django-guardian](https://django-guardian.readthedocs.io/) | **Object permissions** above the form |
| [django-admin-sortable2](https://django-admin-sortable2.readthedocs.io/) | Rows of inlines can be dragged. [Lists stay with Django](#lists-that-stay-with-django) |

![An import that changes one book and adds two, waiting to be confirmed](../_static/screenshots/import.webp)

They can be combined on one class, as their own documentation describes.

**Anyone who may see a list can import into it,** unless `IMPORT_EXPORT_IMPORT_PERMISSION_CODE` names a permission.
That's django-import-export's default, in Django's admin too. `"change"` or `"add"` closes it.

**For files from others, such as price lists,** use [the recipe](price-lists.md). Without it, an import says nothing
if a column is missing, and keeps the old values. There's one [for exports](exports.md) too, with headings and columns
people ask for.

### Boxes that search

[django-autocomplete-light](https://django-autocomplete-light.readthedocs.io/)'s widgets for Select2 and
[django-admin-autocomplete-filter](https://pypi.org/project/django-admin-autocomplete-filter/)'s filter
borrow the jQuery and Select2 of Django's admin. Backroom shows its own search box instead, and asks the
same view of yours. You change nothing. These work:

- `ModelSelect2`, `ModelSelect2Multiple`, `ListSelect2`, `TagSelect2` and `TaggitSelect2`,
- values of other fields with `forward`, except for `forward.JavaScript`,
- a new object from what was typed, with `create_field`,
- groups. Results with HTML in them are shown as text.

A subclass of these works too, with other choices or attributes. It stays as it is if it has its own template,
`render()`, `get_context()`, `Media` or `autocomplete_function`. Then its scripts don't find jQuery, and [check W008](../reference/checks.md#warnings) names it. See
[](jquery.md).

### django-allauth

The pages of [django-allauth](https://docs.allauth.org/) work as they are, with its action to
mark addresses as verified. Two of its fields hold secrets under ordinary names, so tell
Backroom to keep them out of the history with
[`secret_fields`](access.md#secrets):

```python
# In an admin.py of yours
from allauth.mfa.admin import AuthenticatorAdmin
from allauth.socialaccount.admin import SocialAppAdmin

AuthenticatorAdmin.secret_fields = ["data"]
SocialAppAdmin.secret_fields = ["settings"]
```

### django-axes

[django-axes](https://django-axes.readthedocs.io/) locks people out of our log-in page as it
does with Django's. Delete someone's attempts in the list to let them in again.

### django-better-admin-arrayfield

Its script needs the jQuery of Django's admin, so *Add another* does nothing on Backroom's forms, and
[check W009](../reference/checks.md#warnings) names it. You don't need it here: Django's own field gets one
box for each value. Change the import, take `DynamicArrayMixin` off your admin classes, and run
`makemigrations`:

```python
from django.contrib.postgres.fields import ArrayField
```

The migration doesn't touch the database. Leave the package installed for as long as older migrations
import it.

### django-celery-beat

[django-celery-beat](https://django-celery-beat.readthedocs.io/)'s tasks and schedules have
ordinary Backroom pages, with its actions to enable, disable and run tasks. The list of
crontabs says in words when each one runs, such as "At 04:00 AM UTC (0 4 * * *)", where
the package's own page has a script for that.

It holds Django back at 6.0. `pip` refuses to install the two together on 6.1.

### django-constance

[django-constance](https://django-constance.readthedocs.io/)'s settings are one form, with
your groups, a box that fits each kind of value, and **Reset to default**. **History**
shows who changed which setting. `CONSTANCE_ADDITIONAL_FIELDS` and a `change_list_form` of
your own work. If you put your own `admin/constance/change_list.html` in a templates
folder, it isn't used: extend `backroom/packages/constance.html` instead.

### django-guardian with grappelli

If `"grappelli"` is in `INSTALLED_APPS`, django-guardian uses templates of its own for it. On those, the box
with the permissions of one user or group stays empty. If you don't need grappelli any more, take it out.
Otherwise name the usual templates on your class:

```python
class PlanAdmin(GuardedModelAdmin):
    def get_obj_perms_manage_template(self):
        return "backroom/packages/permissions.html"

    def get_obj_perms_manage_user_template(self):
        return "backroom/packages/permissions_edit.html"

    def get_obj_perms_manage_group_template(self):
        return "backroom/packages/permissions_edit.html"
```

### django-hijack

[django-hijack](https://django-hijack.readthedocs.io/)'s **Impersonate** is a column in the
list of users, and in any list whose class uses `HijackUserAdminMixin`. Its notice, with the
button to stop, appears on Backroom's pages too. That notice has a script inside its HTML,
so with a strict Content Security Policy **Hide warning** does nothing. **Stop
impersonating** still works.

If a template of your own has the package's button on a form, with
`{% include "hijack/contrib/admin/button.html" %}`, it does nothing here, because the package's script isn't
loaded. A small form does the same:

```html+django
{# templates/backroom/auth/user/form.html #}
{% extends "backroom/form.html" %}{% load hijack %}
{% block above %}
  {{ block.super }}
  {% if original and request.user|can_hijack:original %}
    <form method="post" action="{% url 'hijack:acquire' %}?next=/" data-turbo="false">
      {% csrf_token %}
      <button class="br-button" name="user_pk" value="{{ original.pk }}">Impersonate</button>
    </form>
  {% endif %}
{% endblock %}
```

### django-impersonate

[django-impersonate](https://pypi.org/project/django-impersonate/) needs nothing from us. The
column of `UserAdminImpersonateMixin`, with `open_new_window` too, and the log with its
filters work as they are.

While you impersonate someone, the admin stays yours, because the package leaves out
addresses that start with `admin/`. If yours is somewhere else, say so:

```python
IMPERSONATE = {"URI_EXCLUSIONS": [r"^backroom/"]}
```

By default, everyone with `is_staff` can impersonate others. `"REQUIRE_SUPERUSER": True` in the
same setting changes that.

Without the right `URI_EXCLUSIONS`, you'd work in the admin as the other person, under their name,
and nothing on the page would tell you so.

### django-modeltranslation

With `TabbedTranslationAdmin` of
[django-modeltranslation](https://django-modeltranslation.readthedocs.io/), the form has one
tab for each language, with all of that language's fields. Fields that aren't translated
stay above them. The package's own tabs are one set for each field, and load jQuery from
another domain. Ours don't.

`TranslationAdmin` shows the languages below each other, as in Django's admin. So do inlines
of either. Languages written from right to left are typed that way.

### django-money

A `MoneyField` of [django-money](https://django-money.readthedocs.io/) is a number and a
currency next to each other, in forms, inlines and `list_editable`. Amounts line up in
lists, and "12,50" is read like "12.50". Filter by currency with `price_currency` in
`list_filter`. Set `CURRENCIES` in your settings, because the box otherwise lists every
currency in the world.

### django-oauth-toolkit

[django-oauth-toolkit](https://django-oauth-toolkit.readthedocs.io/)'s applications, tokens
and grants work as they are, with its action to revoke tokens. Versions before 3
don't hide the code of a grant. Set `secret_fields = ["code"]` on that class, as for
[django-allauth](#django-allauth).

### django-otp

[django-otp](https://django-otp-official.readthedocs.io/)'s `OTPAdminSite` works with
Backroom, and is as strict as with Django's admin:

```python
from django_otp.admin import OTPAdminSite

admin.site.__class__ = OTPAdminSite
urlpatterns = [path("admin/", site_urls(admin.site))]
```

People give their password first, and then a code. Someone whose account has no device is
told to ask for one. The log-in page has a button to send a code if a device needs one, such
as `otp_email`. Devices have ordinary pages, with the QR code of an authenticator app.

Our tests open every address of an admin like this with a password only, and none answers.
A site class of your own that checks `request.user.is_verified()` in `has_permission()` is
as safe. For the log-in page with a code, its `login_form` has to be the package's, or
inherit from it.

Give yourself a device before you turn this on, for example with
`python manage.py addstatictoken`. Without one, nobody can log in to add the first.

### django-solo

The one object of a `SingletonModelAdmin` of
[django-solo](https://github.com/lazybird/django-solo) opens straight from the menu, without
a list in between. It has its history, and no buttons to add or delete.

### django-sortedm2m

The box of [django-sortedm2m](https://github.com/jazzband/django-sortedm2m) needs the jQuery of Django's
admin. **Without it, saving keeps only one of the chosen rows**, so leave the forms that have it to Django:

```python
class PlaylistAdmin(admin.ModelAdmin):
    django_pages = ["form"]
```

System check W008 finds these forms. Pop-ups that open one show Django's form too.

### django-taggit

Tags of [django-taggit](https://django-taggit.readthedocs.io/) are typed with commas between
them, and work in `list_filter`. Its action to merge tags works too. The page where you type
the new name is the package's own, so it keeps Django's look.

### django-two-factor-auth

[django-two-factor-auth](https://django-two-factor-auth.readthedocs.io/) sends people from
the admin's log-in page to its own, and Backroom does too. As with Django's admin, that's
only the way in. To require a second step from everyone, use the package's
`AdminSiteOTPRequired` as your site's class.

### django-waffle

[django-waffle](https://waffle.readthedocs.io/)'s flags, switches and samples have ordinary
pages, with the package's actions to turn them on and off. People on a flag are chosen from a
list, and named.

### Fields, tokens and the rest

These work as they are:

- [django-celery-results](https://django-celery-results.readthedocs.io/): the results of
  tasks and groups.
- [django-countries](https://github.com/SmileyChris/django-countries): one country or several,
  in forms, lists and filters.
- [django-ordered-model](https://github.com/django-ordered-model/django-ordered-model): the
  arrows that move something up or down, in lists and inlines.
- [django-phonenumber-field](https://django-phonenumber-field.readthedocs.io/): in one box, or
  in two with the country's code apart.
- [Django REST framework](https://www.django-rest-framework.org/)'s tokens. Their addresses
  name the user, so the token itself isn't in them.
- [djangorestframework-api-key](https://florimondmanca.github.io/djangorestframework-api-key/):
  a new key is shown once, and revoking it works.

## Also tried

We compared these with Django's admin once, page by page, on Django 5.2 and 6.1. They aren't part of the
tests that run for every version:

| Package | Version | |
| --- | --- | --- |
| [django-debug-toolbar](https://django-debug-toolbar.readthedocs.io/) | 9.0 | Needs [one setting](#django-debug-toolbar) |
| [django-structlog](https://django-structlog.readthedocs.io/) | 12.0 | Works as it is |
| [django-admin-inline-paginator](https://pypi.org/project/django-admin-inline-paginator/) | 0.4 | Works, but isn't needed: use [`per_page`](inlines.md#many-rows) on an ordinary inline |
| [django-auditlog](https://django-auditlog.readthedocs.io/) | 3.4 | Works as it is |
| [django-error-report-2](https://pypi.org/project/django-error-report-2/) | 0.4 | Works as it is |
| [django-filer](https://django-filer.readthedocs.io/) | 3.6 | [Its box for a file](#django-filer) works. Its folders stay with Django |
| [django-flags](https://cfpb.github.io/django-flags/) | 5.3 | Works as it is |
| [django-loginas](https://pypi.org/project/django-loginas/) | 0.3 | Users' pages stay with Django until you [add its button](#django-loginas) |
| [django-mailbox](https://django-mailbox.readthedocs.io/) | 4.10 | Works as it is |
| [django-parler](https://django-parler.readthedocs.io/) | 2.4 | Forms stay with Django until you [add its languages](#django-parler) |
| [django-q2](https://django-q2.readthedocs.io/) | 1.11 | Works as it is |

### django-debug-toolbar

Turbo changes the page without loading it, which takes the toolbar away. Tell it to stay:

```python
DEBUG_TOOLBAR_CONFIG = {"ROOT_TAG_EXTRA_ATTRS": "data-turbo-permanent"}
```

### social-auth-app-django

`UserSocialAuth.extra_data` holds people's access tokens. List it as a [secret](access.md#secrets):

```python
from social_django.admin import UserSocialAuthOption

UserSocialAuthOption.secret_fields = ["extra_data"]
```

### django-filer

**Choose File** opens the folders in a window, as in Django's admin, and dropping a file on the box works. The
folders themselves are pages of the package, in Django's look. Its styles come along with the box.

### django-loginas

Its **Log in as user** comes from a template. As an [object action](actions.md), it's a button of
Backroom's, and the package still decides who may use it:

```python
from django.contrib.auth.admin import UserAdmin
from loginas.views import user_login


class MyUserAdmin(UserAdmin):
    django_pages = []
    object_actions = ["log_in_as"]

    @admin.action(description="Log in as this user")
    def log_in_as(self, request, obj):
        return user_login(request, str(obj.pk))
```

### django-parler

The tabs for the languages come from a template too. Links above the form do the same:

```python
from parler.admin import TranslatableAdmin


class BookAdmin(TranslatableAdmin):
    django_pages = []

    def get_object_links(self, request, obj):
        available = self.get_available_languages(obj)
        tabs = self.get_language_tabs(request, obj, available)
        links = [
            (name, url) for url, name, _code, status in tabs if status != "current"
        ]
        return [*super().get_object_links(request, obj), *links]
```

The heading doesn't say which language is open. We haven't tried its inlines with tabs, or deleting a translation.

## Templates of your own

If you replaced one of a package's templates by naming yours on the class, such as
`import_template_name`, `object_history_template` or `obj_perms_manage_template`, yours is
used. A change to a package's template by its path, such as
`templates/reversion/shop/order/revision_form.html`, isn't. Extend one of
[ours](templates.md) instead. They're in
`backroom/packages/`.

## Lists that stay with Django

Lists that need the package's own scripts, or do something that ours would skip, stay Django's.
Everything else on the model is Backroom's:

- `SortableAdminMixin` of django-admin-sortable2, whose rows are dragged by its script.
- A `TreeAdmin` of [django-treebeard](https://django-treebeard.readthedocs.io/) with a
  `move_node()` or `try_to_move_node()` of your own, or for trees of the kind `LT_Node`. The others
  have [Backroom's tree](lists.md#trees).
- An `MPTTModelAdmin` of [django-mptt](https://django-mptt.readthedocs.io/) with
  `list_editable`.
- Either of them with a list template of your own.

Set `django_pages = []` on the class for Backroom's list. The rows can't be dragged there, and
with `list_editable` it isn't a tree.
[More about this choice](moving-over.md#pages-with-templates-of-your-own)

An inline of django-admin-sortable2 that counts down, with `ordering = ["-place"]`, shows its
rows in the right order, but they can't be dragged. Count up, or use
[`ordering_field`](inlines.md#rows-that-can-be-dragged).

## Other packages

Except for django-admin-rangefilter, these aren't part of our own tests. We tried them once, in
real projects.

[django-admin-rangefilter](https://github.com/silentsokolov/django-admin-rangefilter)'s
filters for dates, times and numbers work, with our own boxes. So you can keep them, or use
[ours](lists.md).

[django-nested-inline](https://github.com/s-block/django-nested-inline)'s forms stay
Django's, because inlines inside inlines need its template and scripts. To move such a form,
give the middle model a page of its own with ordinary inlines, and link the two.
[The online courses](../examples/courses.md) do that over four levels.

[django-polymorphic](https://django-polymorphic.readthedocs.io/)'s inlines of mixed types
keep Django's form. To move such a form, use one ordinary inline for each type. Its lists and
the pages of each type only lose the package's breadcrumbs, so set `django_pages = []` there.

[django-grappelli](https://django-grappelli.readthedocs.io/)'s templates aren't used. It can stay
installed, which you need if pages of your own load its scripts. Otherwise remove it.
[With django-guardian](#django-guardian-with-grappelli), it needs a few lines.
**Turn `autocomplete_lookup_fields` into Django's `autocomplete_fields`,** or people get a
box for a bare number. `related_label()` and `autocomplete_search_fields()` have no effect:
the label is the object's `str()` unless you write
[`get_lookup_label()`](../reference/modeladmin.md#lookups), and the search is the other
class's `search_fields`. `GRAPPELLI_ADMIN_TITLE` isn't read either: set `site_header` on your
admin site.

[django-handleref](https://github.com/20c/django-handleref) draws the history and its
versions with templates of its own. Keep those pages by naming `"history"` in
[`django_pages`](moving-over.md#pages-with-templates-of-your-own), and give them our frame
by letting your copies of its templates
[extend `backroom/base.html`](templates-and-scripts.md).

[django-sitetree](https://django-sitetree.readthedocs.io/) draws its tree with its own
template, so that form stays Django's.

[django-admin-interface](https://github.com/fabiocaccamo/django-admin-interface) only
affects pages that are left to Django.

[django-admin-index](https://github.com/maykinmedia/django-admin-index)'s groups aren't used, on the home page or
in the menu. Write them down in [`SIDEBAR`](look.md#sidebar).

[django-rq](https://github.com/rq/django-rq)'s pages for its queues and jobs work, with Django's look. No check
says so, since they are pages of its own.

[django-tinymce](https://django-tinymce.readthedocs.io/)'s editor works as it is.

[django-leaflet](https://django-leaflet.readthedocs.io/)'s maps need
[two lines of CSS](maps.md#with-django-leaflet).

[django CMS](https://docs.django-cms.org/) opens admin pages in the windows of its toolbar, and those only close after
saving if the page is Django's. Leave its page settings to Django, with `django_pages = ["form"]` on the
class, and try each window of the toolbar before you switch. In the one project where we tried it, that
took more than a line.

A package's site class may name a template of its own for the log-in page, as
django-helusers does, or set one on `admin.site`, as django-google-sso does. That page is then the package's,
with its button for another way to log in, and check W004 names it. To have ours, set it to `None` and
[add the button yourself](templates.md#log-in-page).

### Those that need a few lines of yours

- [dj-stripe](https://dj-stripe.dev/)'s templates add a link to Stripe, which
  `get_object_links()` can do, and *Sync all*, which needs
  [a link above the list](moving-over.md#look-at-your-bulk-actions). Its pages stay Django's
  until you set `django_pages = []` on its base class.
- [django-pghistory](https://django-pghistory.readthedocs.io/)'s *Events* links come from
  templates that aren't used. Add them with `get_object_links()`.
- [django-object-actions](https://github.com/crccheck/django-object-actions) names templates
  of its own, so its pages stay Django's. Set `django_pages = []`, and link to the view that it
  adds for each button:

  ```python
  class ShipmentAdmin(DjangoObjectActions, admin.ModelAdmin):
      django_pages = []
      change_actions = ["reprint"]

      def get_object_links(self, request, obj):
          links = []
          for name in self.get_change_actions(request, str(obj.pk), ""):
              keys = {"pk": obj.pk, "tool": name}
              url = reverse("admin:shop_shipment_actions", kwargs=keys)
              label = getattr(getattr(self, name), "label", name.replace("_", " "))
              links.append((label, url))
          return links
  ```

  The package's view doesn't ask for a permission, and a link is enough to start it. Better, make them
  [object actions](actions.md): those need a POST and the permission to change the object, and can ask first.
- [django-admin-cursor-paginator](https://pypi.org/project/django-admin-cursor-paginator/)'s
  lists stay Django's, because pages without numbers need its template.

### If yours isn't on this page

Most packages need nothing: a widget, a filter, a field, or a page that they add through
`get_urls()` works as it does [in your own code](moving-over.md#what-carries-over). If a
package brings a template for one of Django's pages, that page is
[left to Django](moving-over.md#pages-with-templates-of-your-own), and check W004 says so.

What such a template adds is often a link or a button. You can add those yourself with
[three methods](../reference/modeladmin.md#links-and-buttons).
