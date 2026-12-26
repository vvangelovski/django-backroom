# Third-party packages

Take one package at a time. Search `docs/guides/packages.md` for its name instead of reading it all.

## Listed there

| Which | What to do |
| --- | --- |
| **Nothing to do:** admin-autocomplete-filter, admin-rangefilter, autocomplete-light, axes, celery-beat, celery-results, countries, guardian, hijack, import-export, ordered-model, phonenumber-field, REST framework's tokens and API keys, reversion, simple-history, solo, taggit, waffle | Leave its classes and settings alone. Don't import or register anything of Backroom's |
| **One setting to think of:** allauth, constance, debug-toolbar, impersonate, modeltranslation, money, oauth-toolkit, otp, social-auth | Read its section. It's about secrets, languages, currencies or who gets in |
| **Tried once, fine as they are:** auditlog, error-report-2, flags, mailbox, q2. admin-inline-paginator too, but `per_page` replaces it | Nothing |
| better-admin-arrayfield | Django's own `ArrayField` instead, which has the boxes here. Its section says how |
| guardian, with `grappelli` installed | **Its permission box is empty.** Take grappelli out, or copy the three methods from "django-guardian with grappelli" |
| **A button or tabs to add back:** loginas, parler | Copy the few lines from its section |
| **A tree in the list:** mptt, treebeard | Nothing to set, and `django_pages` isn't needed. **Move a row and undo it to see that it works.** With move rules of your own (treebeard) or `list_editable` (mptt), the list stays Django's, and W004 says so |
| **Lists stay with Django:** `SortableAdminMixin` of admin-sortable2 | Leave it so, since people drag there. **Drag a row to see that it works.** The other pages are Backroom's |
| **Never "nothing to do":** object-actions, admin-index, rq, leaflet, django CMS | Read what the guide says under "Other packages" |
| **Forms stay with Django, or need a few lines:** nested-inline, polymorphic, sitetree, dj-stripe, pghistory, handleref, grappelli, admin-cursor-paginator | Read its section |

**Don't "fix" W004 for a list that people reorder by dragging.** `django_pages = []` there takes
the dragging away.

On Django before 5.2, name the package's version from the table "On an older Django".

## Not listed

1. **Read its `admin.py` and its `templates/admin/`:**

   ```sh
   PACKAGE=the_import_name
   FOLDER="$(python -c "import $PACKAGE; print($PACKAGE.__path__[0])")"
   find "$FOLDER" -path '*templates/admin*'; grep -rnE "_template|get_urls|class Media|jQuery|render\(" "$FOLDER" --include='*.py'
   ```

2. **Run `manage.py check`.** W004 names pages that stay with Django, W003 replaced templates by their
   well-known names. W003 can't know a template that the package made up.
3. **Decide by what it does:**

   | It brings | Then |
   | --- | --- |
   | Fields, widgets, filters, actions, `get_urls()` | Nothing to do, unless `check` says W008 or W009 or `grep -rl django.jQuery "$FOLDER"` finds a script: `docs/guides/jquery.md`. Try each once |
   | Middleware that reads the session or the answer | Leave a page open for a minute, and read the log |
   | A template that adds a link or button | `django_pages = []`, and add it back with `get_object_links()` or `get_list_links()` |
   | A template with a warning | `messages.warning()` in `change_view()`, on `GET` |
   | A template drawn by its own script, such as a tree | Leave that page to Django |
   | A page that extends `admin/base_site.html` | It works, in Django's look. To match, a copy of its template that extends `backroom/base.html`, and a `TemplateResponse` |
   | `login_template`, on a site class or set on `admin.site` | W004: the page stays the package's. Leave it, or set it to `None` and add its button. **Say so if it had another way to log in** |
   | A second step to log in | Keep it, and try to get in with only a password |
   | A field with a secret under an ordinary name | `secret_fields` on its class |

4. **Change its classes from your own `admin.py`,** without a fork. If they share a base class, once is
   enough:

   ```python
   from thepackage.admin import BaseAdmin

   BaseAdmin.django_pages = []
   BaseAdmin.secret_fields = ["payload"]
   ```

   For a method such as `get_object_links()`, unregister its class and register a subclass.

## Check

What the package adds to Django's admin, item by item, is there in Backroom, or you say in the
report that it's gone. Try it as someone with few permissions. `jobs/check.md` compares the rest.
