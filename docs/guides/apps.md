# An app for everyone

An admin is usually for a few people who look after a site. It can also be the application itself: for
everyone in a company, or for customers who sign up. Backroom suits the parts where people work in lists,
forms, approvals and figures. A calendar to drag things in, or a phone screen for one task, is
[a page of your own](templates-and-scripts.md#pages-of-your-own) within it.

This page has what's different then. For the rest, start with [the examples](../examples/index.md).

## Let everyone in

Django's admin asks whether someone is staff, in two places: `has_permission()` of the site, and the form of its
log-in page. Change both, on a site of your own:

```python
# daysoff/site.py
from django.contrib import admin
from django.contrib.auth.forms import AuthenticationForm


class DaysOffSite(admin.AdminSite):
    site_header = site_title = "Days off"
    index_title = "Welcome"  # The heading of the home page.
    site_url = None  # No link "View site": this is the site.
    login_form = AuthenticationForm

    def has_permission(self, request):
        return request.user.is_active
```

Make it [the default site](inv:django:std:label#overriding-default-admin-site), so that `admin.site` is yours, and
serve it wherever you like, also at the root:

```python
urlpatterns = [
    path("api/", include("daysoff.api")),
    path("", site_urls(admin.site)),  # Last, because it answers every address below it.
]
```

**Everyone who has an account can now log in.** What they may see and do still depends on their permissions, so give
each role a group. Then keep people apart where you ask the database:

- `get_queryset()` decides what exists for someone. Without a rule there, they see everything of a model they may view.
- The choices of a form, filters, files and the home page need a rule of their own.
  [The help desk](../examples/helpdesk.md#how-clients-are-kept-apart) has the whole list, and tests to copy.
- Remove what isn't theirs from the site, such as `auth.Group`.

To log in with an e-mail address, make a
[user model](inv:django:std:label#auth-custom-user) with `USERNAME_FIELD = "email"` before the first `migrate`. The
log-in page then asks for that. The menu shows what `get_short_name()` returns, and the user name if that's empty.

(cards)=
## Forgotten passwords and invitations

Django has the views. `backroom/card.html` gives them the look of the log-in page, for people who are logged in and
for those who aren't. Put them on the site, but not in `admin_view()`, which would ask for a login:

```python
from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

page = {"template_name": "daysoff/password.html"}


class DaysOffSite(admin.AdminSite):
    ...

    def get_urls(self):
        return [
            path(
                "password/forgotten/",
                auth.PasswordResetView.as_view(
                    **page,
                    email_template_name="daysoff/password.txt",
                    success_url=reverse_lazy("admin:password_sent"),
                    extra_context={"title": "Forgotten your password?"},
                ),
                name="admin_password_reset",  # The log-in page links to this name.
            ),
            path(
                "password/sent/",
                auth.PasswordResetDoneView.as_view(
                    **page, extra_context={"title": "Look in your mail"}
                ),
                name="password_sent",
            ),
            path(
                "password/<uidb64>/<token>/",
                auth.PasswordResetConfirmView.as_view(
                    **page,
                    post_reset_login=True,
                    success_url=reverse_lazy("admin:index"),
                    extra_context={"title": "Choose a password"},
                ),
                name="password_new",
            ),
            *super().get_urls(),
        ]
```

```html+django
{# daysoff/templates/daysoff/password.html #}
{% extends "backroom/card.html" %}
{% load backroom %}
{% block card %}
  {% if validlink is False %}
    <p>This link was used already, or it's too old.</p>
    <p><a href="{% url 'admin:admin_password_reset' %}">Send me a new one</a></p>
  {% elif form %}
    <form method="post" data-turbo="false">
      {% csrf_token %}
      {% form form %}
      <button class="br-button br-button-primary">Go on</button>
    </form>
  {% else %}
    <p>If we know that address, a link is on its way.</p>
  {% endif %}
{% endblock %}
```

```html+django
{# daysoff/templates/daysoff/password.txt #}
Choose a password here: {{ protocol }}://{{ domain }}{% url 'admin:password_new' uidb64=uid token=token %}
```

The heading is `title`, and the block `heading` replaces it. The logo, or else `site_header`, and the colours are the
site's.

An invitation is the same link, sent to someone who has no password yet:

```python
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def invitation(request, user):
    user.set_unusable_password()
    user.save()
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    url = reverse("admin:password_new", kwargs={"uidb64": uid, "token": token})
    return request.build_absolute_uri(url)
```

It works for as long as {setting}`PASSWORD_RESET_TIMEOUT` says, three days by default. **Only call this for a new
account**, because it takes the password away.

(words)=
## Say it in your words

"Change request: Marko, 1 February", "Save and add another" and "History" are words of an admin. `page_labels` has
yours, and `None` leaves something out:

```python
@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    page_labels = {
        "add": "Ask for days off",
        "change": "Days off",
        "view": "Days off",
        "list": "My requests",
        "save": "Send",
        "save_and_continue": None,
        "save_and_add_another": None,
        "delete": "Withdraw",
        "history": None,
    }
```

| Name | What it is |
| --- | --- |
| `add` | The button above the list, and the heading of the page it leads to |
| `change`, `view` | What's before the object's name in the heading. With `None`, only the name is there |
| `list` | The link from a form back to the list |
| `save`, `save_and_continue`, `save_and_add_another`, `delete` | The buttons under a form |
| `history` | The link to the history |

`get_page_labels(request, obj=None)` can give other words to each role, or while an order is a draft. `None` only
hides something. Who may do it is for the permissions to say, and the history keeps its address.

`delete` is also the heading and the button of the page that asks first. The question on it stays ours.

To say something else than "Days off: Marko, 1 February", pass `title`. As in Django, the object's name is then a line
of its own below the heading. `subtitle` puts something else there, and `None` nothing:

```python
def change_view(self, request, object_id, form_url="", extra_context=None):
    extra_context = {
        "title": "Your days off",
        "subtitle": "Marko decides within a week",
        **(extra_context or {}),
    }
    return super().change_view(request, object_id, form_url, extra_context)
```

More buttons:

- [`get_add_buttons()` and `get_object_buttons()`](../reference/modeladmin.md#links-and-buttons) add some that save and
  do something else, such as "Save and send".
- `@action(primary=True)` makes ["Yes, approve"](actions.md) the main button above a form.

The names of models are Django's `verbose_name` and `verbose_name_plural`. They're also used in sentences and counts,
such as "12 requests", so use nouns.

## A smaller menu, or none

Someone who has two pages doesn't need two search boxes. `SIDEBAR` and `SIDEBAR_TOOLS` can each be the path of a
function that decides for each request:

```python
BACKROOM = {
    "SIDEBAR": "daysoff.menu.sidebar",
    "SIDEBAR_TOOLS": "daysoff.menu.tools",
}
```

```python
# daysoff/menu.py
def sidebar(request):
    if request.user.groups.filter(name="Pickers").exists():
        return False  # No menu at all.
    return [{"title": "", "items": ["daysoff.Request"]}]


def tools(request):
    if request.user.is_staff:
        return ["search", "find", "theme"]
    return ["theme"]
```

`"search"` is the button for Ctrl K, `"find"` the box *Find a page*, and `"theme"` the choice of light or dark.
This only decides what's drawn. Without `"search"`, the search still answers someone who knows its address, with
what they may see anyway.

People without a menu can't log out, so give them a link or a button on a page of yours.

A single page without the menu, for a scanner or a screen on the wall, extends `backroom/plain.html` instead of
`backroom/base.html`:

```html+django
{% extends "backroom/plain.html" %}
{% block content %}
  <h1>{{ title }}</h1>
  ...
{% endblock %}
```

Open pages stop [asking for news](live.md) after 15 minutes without a key or the mouse. For a tablet on a stand, set
[`LIVE_IDLE`](../reference/settings.md#live_idle) to more seconds, or to `None` so that they never do.

## What to put elsewhere

- **Pages for strangers,** such as a price list or a customer's link to an invoice, are ordinary Django views. They don't need
  anything of Backroom.
- **Several workspaces for one person:** keep the current one in the session or on the user, and filter by it in
  `get_queryset()`. An address such as `<int:workspace>/` in front of `site_urls()` doesn't work, as with
  Django's admin. Two tabs then share one workspace.
