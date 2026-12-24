# Something doesn't work

Find the symptom, check the cause, then fix it. All of these came up in trials with whole projects.
**First compare with Django's admin** at a second address, or with
`scripts/compare_admins.py`: a good part of what looks like a fault was there before.

## The page fails or looks wrong

| Symptom | Cause | Fix |
| --- | --- | --- |
| Every page is a server error once `DEBUG` is off: "Missing staticfiles manifest entry" | `collectstatic` hasn't run since installing | Run it, also in the `Dockerfile` or deploy script |
| A page still looks like Django's | A template or method of the project's or a package's | `manage.py check`: W004 names it. Then step 4 of `jobs/move.md` |
| It looks like Django's, and W004 is silent | The page extends `admin/base_site.html` | Extend `backroom/base.html`, return a `TemplateResponse` |
| A page of the project's own has an empty menu | It's made with `render()` | `TemplateResponse(request, template, context)` |
| Its fields sit under each other, without a style | Class names were guessed | `{% load backroom %}` and `{% form form %}` |
| `change_view()` leads to Django's page | `admin.ModelAdmin.change_view(self, …)` | `super().change_view(…)` |
| No styles or scripts, only on the server | A content security policy, or a proxy that lets some addresses through | Both are in `docs/guides/deploying.md` |
| `NoReverseMatch`, or links to the other admin | Two admins at once | `reverse(…, current_app=request.current_app)`. Only Backroom's gets a `name` |
| A link or button is gone, without a warning | A template for the whole admin, or one that a package made up | Search `templates/admin/` in the project and its packages. Add it back with `get_object_links()` or `get_list_links()` |
| A list with a paginator of its own fails | The paginator doesn't go by page numbers | Take `django_pages = []` away. The list stays Django's |

## Saving

| Symptom | Cause | Fix |
| --- | --- | --- |
| 400, `TooManyFieldsSent` | Over 1,000 values in the form, as in Django's admin | `lazy` or `per_page` on the longest inline. Read what they do to `clean()` first: `docs/guides/inlines.md` |
| 422 instead of 200 | A form with a mistake answers 422 | Right as it is. For a test, see below |
| A form on a page of your own "does nothing" | It answers a mistake with 200 | Status 422 for a mistake, a redirect after success |
| A download from a form or link doesn't arrive | Turbo took the answer | `data-turbo="false"` on the form or link |
| A total is too low since an inline is `lazy` or has pages | It adds up the formset, which doesn't have all rows | Add up in the database, after saving |
| A rule over all rows isn't checked | `clean()` of a `lazy` formset only runs once it's open | Don't make that inline `lazy` |

## Scripts and styles

| Symptom | Cause | Fix |
| --- | --- | --- |
| `django is not defined`, `$ is not a function` | There's no `django.jQuery` | `docs/guides/jquery.md`: rewrite the few lines, or bring a jQuery along |
| A script works after a reload, and not after a click | `DOMContentLoaded` runs once | A Stimulus controller. On a page of your own, also `<meta name="turbo-visit-control" content="reload">` in `head` |
| A script doesn't see new inline rows | The blank row is in a `<template>`, not in the page | Listen for `formset:added` |
| A script finds nothing | It looks for Django's HTML | `field-<name>` and `column-<name>` are the same. `.readonly` is `.br-value`. For others see `docs/guides/jquery.md` |
| `$("#id_x").val()` is a name, not a number | `#id_x` is the box of a look-up. The value is in the hidden `<select>` | `[name="x"]` |
| Check W008 | A box borrows Django's jQuery | `docs/guides/jquery.md` |
| A package's CSS wins over `STYLES` | `Media` comes later | A more exact selector |
| A look-up button is missing, only the box for a number is there | A subclass of `ForeignKeyRawIdWidget` with a template, `Media` or `get_context()` of its own, which needs Django's script | The plain widget or `raw_id_fields` |
| Look-ups on a page of your own don't work | `{{ media }}` of a `ModelAdmin` loads Django's scripts | `{% load backroom %}` and `{% form form %}` |
| `Stimulus is not defined` | The script runs before ours | `defer` |
| A colour is unreadable in the dark theme | It's named once | `light-dark(a, b)` |

## Lists and search

| Symptom | Cause | Fix |
| --- | --- | --- |
| The action menu is gone | It appears once a row is ticked | Right as it is |
| An action that needs no row can't be reached, such as "Sync all" | The same | A page of its own, and a link from `get_list_links()` |
| Ctrl K is slow | It searches all models with `search_fields`, also the biggest | `BACKROOM = {"SEARCH": ["shop.Order", …]}` |
| Ctrl K leaves a model out | It has no `search_fields`, its search fails, or it was too slow | The log says which. Often a foreign key in `search_fields`: write `customer__name` |
| Ctrl K doesn't find a record by its name | The name is a secret, or in `secret_fields` | For personal data, use `unrecorded_fields`, which only keeps values out of the history |
| A filter lacks something it had | It has a template of its own, and its choices are links, so Backroom lists them itself | Offer it as another choice, or use a filter from `docs/guides/lists.md` |
| A filter shows as a chip without a name | A package hid it with an empty `template` | Return `False` from its `has_output()` |
| A box for a bare number instead of a search | Grappelli's `autocomplete_lookup_fields` | Django's `autocomplete_fields` |
| A look-up shows too little | It's `str(obj)` | `get_lookup_label(self, obj)` on the other model's class |

## Log-in and access

| Symptom | Cause | Fix |
| --- | --- | --- |
| A password is enough, though there's a second step | The step was tied to the address, and Backroom has another | Protect the new one as well. Better, put the check in the site's `has_permission()` |
| Another way to log in is gone, such as single sign-on | A package's `login_template`, set to `None` | Add the button in `login.html`: `jobs/templates.md` |
| Someone who may only view runs a bulk action | It names no permission, as in Django | `@admin.action(permissions=["change"])`. Report it, since Django's admin has it too |
| A secret shows in the history | `HISTORY_VALUES` is on, its field has an ordinary name | `secret_fields`. Take out what was stored before: `docs/guides/access.md` |

## Tests that fail after the move

Change what a test looks for, not what it proves.

| The test | Now |
| --- | --- |
| Expects 200 for a refused form | 422, also in `assertContains(…, status_code=422)` |
| Uses `context["adminform"]` | `context["form"]` |
| Uses `context["inline_admin_formsets"]` | Look for the text on the page |
| Looks for `<td class="field-x">` or `>Text</a>` | Look for the text. Cells carry other classes too |
| Looks for "403 Forbidden" | The status is 403, and the page is ours |
| Posts an action nobody offers | A redirect and a message, not 200 |
| Deletes the account it's logged in with | Also needs `_lockout=1` |

More in `docs/guides/moving-over.md`, under "Your tests".

## Still stuck

1. `manage.py check`, and search `docs/` for the words of the message.
2. Try the page in Django's admin. If it's the same there, it's the project's or Django's.
3. Make it small: one model, one option, and see which line brings the fault.
4. **Don't work around it with undocumented parts of `backroom`.** `django_pages = ["form"]` leaves
   that page to Django meanwhile. Tell the user, with the steps, so that they can
   [report it](https://github.com/vvangelovski/django-backroom/issues).
