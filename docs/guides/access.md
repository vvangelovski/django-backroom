# Access

The rules you have for who may do what stay as they are. Backroom adds no permissions of its
own. It asks your `AdminSite` who may come in, and each `ModelAdmin` what they may do, with the
same methods as Django:

- {meth}`AdminSite.has_permission() <django.contrib.admin.AdminSite.has_permission>`
- {meth}`~django.contrib.admin.ModelAdmin.has_view_permission`,
  {meth}`~django.contrib.admin.ModelAdmin.has_add_permission`,
  {meth}`~django.contrib.admin.ModelAdmin.has_change_permission`,
  {meth}`~django.contrib.admin.ModelAdmin.has_delete_permission` and
  {meth}`~django.contrib.admin.ModelAdmin.has_module_permission`
- {meth}`~django.contrib.admin.ModelAdmin.get_queryset`, for which objects exist at all

The object is passed along wherever Django does, so rules for each object work.

If several companies or teams share one admin, see
[how the help desk example keeps them apart](../examples/helpdesk.md#how-clients-are-kept-apart), and
what's easy to miss.

## Logging in

A login of your own, or one with a second step, keeps working if it's part of the
`AdminSite` class: its `login()`, `login_form` or `has_permission()`.

The same goes for a package that puts its own `login()` on Django's class, as
[django-two-factor-auth](packages.md#django-two-factor-auth) does. Whatever you use for a
second step, try it before you go live: log in with only a password, at the admin's own
log-in address.

If the second step is attached to the address instead, such as middleware or a proxy rule for
`/admin/`, it only protects that address.
[Mind this if you serve two admins.](moving-over.md#try-it-beside-djangos-admin)

A log-in page that isn't part of the site class can keep its address. Put it above the admin's,
because Django uses the first that matches:

```python
urlpatterns = [
    path("admin/login/", my_login),
    path("admin/", site_urls(admin.site)),
]
```

If your project closes the admin's own log-in page, let that address lead to the one you use
instead. Links such as *Log in in a new tab* go there. After logging out, people come to
`LOGOUT_REDIRECT_URL`, or to the log-in page if you haven't set it.

A login that runs out while someone types doesn't cost them their work: [the form
stays](forms.md#a-save-that-cant-get-through), with a link to log in in another tab.

## Who changed what

People with the permission `admin.view_logentry`, "Can view log entry", get a link
*Everyone's changes* on the home page. It leads to a list of who added, changed or deleted
what, and that's where to look up a deletion, as a deleted object has no history page.
The list can't be edited. Give the permission with care: the list names objects of every
kind, also those that someone couldn't open otherwise.

If your project registers `LogEntry` itself, yours is used instead.

## Who may change users

With Django's own `UserAdmin`, anyone with the permission
"Can change user" can make themselves a superuser, and set a superuser's password. That's
[how Django has it](inv:django:std:doc#topics/auth/default), and Backroom doesn't change
it. If some of your staff should look after accounts without that power, limit it:

```python
@admin.register(User)
class StaffAdmin(UserAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if request.user.is_superuser:
            return fields
        return [*fields, "is_superuser", "is_staff", "groups", "user_permissions"]

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)
```

`has_delete_permission()` needs the same three lines. The example shop has all of it.

## Bulk actions

An action runs for everyone who can see the list, unless it names a permission. That
includes people who may only view. It's Django's rule, and easy to miss:

```python
@admin.action(description="Publish", permissions=["change"])
def publish(modeladmin, request, queryset): ...
```

An import works the same way: see [django-import-export](packages.md#pages-that-backroom-replaces).

[Row and page actions](actions.md) are stricter. They need the change permission unless
you say otherwise.

## Checks around a view

If you put a check of your own around one of the admin's views in `get_urls()`, or into an
overridden view, it protects Backroom's page as well. Here, `superusers_only` is a decorator of
the project's:

```python
def get_urls(self):
    delete = self.admin_site.admin_view(superusers_only(self.delete_view))
    return [
        path("<path:object_id>/delete/", delete, name="shop_order_delete"),
        *super().get_urls(),
    ]
```

Backroom has some addresses that Django doesn't. They ask your views too:

| What | Which check applies |
|---|---|
| [Opened rows](lists.md) and row actions | the one on the list, `changelist_view()` |
| [Actions](actions.md) on an object's page | the one on the form, `change_view()` |
| Records in the [search box](search.md) | the one on the list. A model whose list would refuse someone is left out |

For that, Backroom runs your view up to `super()`, and stops there. A view that raises
`PermissionDenied`, answers with an error, or redirects to another page has refused. What the view
does before `super()` happens each time, so keep that quick and without side effects.

Two things only ask the `has_…_permission()` methods and `get_queryset()`, never your views: the
choices in a searchable select, as in Django's admin, and [live updates](live.md), which say who
else has a form open. So a rule about who may see what belongs in those methods. Then it holds
everywhere. A check around a view is for a page as a whole.

## Secrets

Some values can be set but shouldn't be read again, such as an API key. Backroom can show
values in two places where Django's admin doesn't: when
[two people change the same thing](forms.md#when-two-people-edit-the-same-object), and in the
[history](forms.md#history), if you turn that on. So that no
secret turns up there, it leaves out fields

- that use {class}`~django.forms.PasswordInput`, or a widget of yours that doesn't show
  what's stored,
- called just `key`,
- with one of these anywhere in the name: `passw`, `passphrase`, `secret`, `token`, `signature`,
  `credential`, `auth_code`, `recovery_code`, `backup_code`, `verification_code`, `api_key`,
  `private_key` or `access_key`,
- with `pass`, `pwd`, `pin`, `otp`, `cvv` or `cvc` as a word of its own, such as `mail_pass` but
  not `passenger`,
- that you list in `secret_fields`.

The history also leaves out, whatever the field is called:

- a password inside an address, as in `imap://anna:password@example.com`,
- in JSON, what has one of these names as its key,
- fields that only the form has, and not the model, because your code may encrypt them before
  they're stored,
- model fields with `Encrypted` in the name of their class.

If two people have the same form open and one of them changes a secret, the new one stays, and the
other is told which field it was. The message shows "…" instead of the value. This needs a box that
shows what's stored. For one that's always empty, your own code decides what an empty box means.

It can't recognise a secret in an ordinary text field called `payload` or `endpoint`. Name those:

```python
class WebhookAdmin(admin.ModelAdmin):
    secret_fields = ["endpoint"]
```

The history still says that such a field changed.

The [search box](search.md) doesn't show a record that is named by such a value, as API
tokens often are. It has a link to the list of matching tokens instead, for those who may
see that list.

### Personal data in the history

With [`HISTORY_VALUES`](../reference/settings.md#history-values), the history keeps old values in
Django's log for as long as the log is kept. If your project
deletes or anonymizes names, phone numbers or number plates after a while, that code doesn't
reach the log. List such fields:

```python
class ParkingAdmin(admin.ModelAdmin):
    unrecorded_fields = ["registration_number"]
```

The history then says that the field changed, without the values. Unlike with
`secret_fields`, people still find the record with Ctrl K, and are warned about each other's
changes. Values that were stored before you listed a field aren't shown any more, but they're
still in the log.

### Values that are in the log already

Up to version 0.1.0b3, old and new values were kept unless you turned that off. While
`HISTORY_VALUES` is off, nobody sees them, but they're still in the table `django_admin_log`. This takes them out, and leaves the
names of the fields. Run it once, in `python manage.py shell`:

```python
import json
from django.contrib.admin.models import LogEntry

for entry in LogEntry.objects.filter(change_message__contains='"values"').iterator():
    try:
        message = json.loads(entry.change_message)
        for part in message:
            part.get("changed", {}).pop("values", None)
    except (AttributeError, TypeError, ValueError):
        continue  # Not one of ours.
    entry.change_message = json.dumps(message)
    entry.save(update_fields=["change_message"])
```

Django's own part of the log has the name of each object, so think of that if your
`__str__()` has personal data in it.

### What this doesn't cover

This is only about the places where Backroom repeats a value. The form itself shows
whatever its widget shows, as it always did.

## What isn't checked for you

- Pages from `get_urls()`, beyond being allowed into the admin.
- What the [home page](home-page.md) function returns.
- `permission` on a sidebar link only hides the link.
- Fields hidden by `conditional_fields` are still in the page's source.
- HTML from the [rich text](forms.md#rich-text) editor isn't cleaned.

## Locking yourself out

If saving your own account would take away your access, the form asks first. Deleting it
does too. Switching off your own password shows a warning beside the button.

## Deleting accounts

Django deletes the history of what someone changed along with their account. The page that
asks for confirmation says how many entries that is, and suggests making the account
inactive instead.
