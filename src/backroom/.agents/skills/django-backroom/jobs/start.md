# Build a new project

For an admin that's the whole application, or most of it: a help desk, bookings, stock, field work.
Backroom gives you lists, forms, permissions, history and live updates. What you write is the
rules, and who may do what.

## 1. Ask before you write

Models are cheap to change now, and expensive later. If the user hasn't said, ask, in one message:

1. **Who works in it?** Name the roles, and what each does on a normal day. One does it on a phone?
2. **What may each not see?** Clients, branches or teams in one database decide how you build
   everything. Adding that later means going through every query.
3. **What goes through steps?** Orders, tickets, drafts: from which status to which, and who may.
4. **What must never happen?** Two bookings for one room, a signed report that changes.
5. **What changes by itself,** such as sensors or orders from a website? How many rows in a year?

If you can't ask, decide, and list what you assumed at the top of your answer.

## 2. Build in this order

Each step can be tried before the next.

1. **Project.** `docs/tutorial.md`: install, `"backroom"` and `"django.contrib.admin"` in
   `INSTALLED_APPS`, `site_urls(admin.site)` in `urls.py`. If accounts need more than a name and a
   password, or could one day, make a user model of your own before the first `migrate`.
2. **Models with their rules.** What's never allowed goes into `clean()`, and into a
   `UniqueConstraint` or `CheckConstraint` where the database can hold it. A form shows both as a
   message. `save()`, `update()` and scripts skip `clean()`.
3. **Who sees what,** as one method on the queryset:

   ```python
   class TicketQuerySet(models.QuerySet):
       def visible_to(self, user):
           if user.is_superuser:
               return self
           return self.filter(client__people=user)
   ```

   Someone who has no client yet has to see nothing, not everything. Test that.

   Lists, forms, look-ups, search and live updates all go through `get_queryset()`, so call it
   there. **A form's choices don't:** limit them too, or a browser can send another client's number.

   ```python
   class TicketAdmin(admin.ModelAdmin):
       def get_queryset(self, request):
           return super().get_queryset(request).visible_to(request.user)

       def formfield_for_foreignkey(self, db_field, request, **kwargs):
           if db_field.name == "project":
               kwargs["queryset"] = Project.objects.visible_to(request.user)
           return super().formfield_for_foreignkey(db_field, request, **kwargs)
   ```

   What else can tell too much: `docs/examples/helpdesk.md`.
4. **Roles** as groups, with their permissions written down in one file, `roles.py`. Log in as
   the lowest role while you work, not as the superuser.
5. **`admin.py`,** plain at first: `list_display`, `search_fields`, `list_filter`,
   `autocomplete_fields`, `list_select_related`, inlines. Then what the daily work asks for, from
   `jobs/recipes.md`. Don't add an option because it's there.
6. **Buttons for each step** of a status, below. Make the status itself read-only.
7. **A home page for each role:** what waits for this person, with links to the filtered lists.
8. **A seed command,** `seed_<name>`: an account for each role, and enough made-up data that lists
   have pages and each status occurs. Let it refuse to run without `DEBUG`, since the passwords are known, and in
   a database that has data. Generate files and pictures. Don't download any.
9. **Tests that log in as each role:** they open every page they should, and can't reach what they
   shouldn't, also by typing its address.
10. **Colours, logo and menu,** last: `jobs/brand.md`.

## 3. A step of a status

Not a drop-down that anyone may set to anything. A button that's there only when it's allowed, and
that says who did it:

```python
from django.contrib import admin

from backroom import live
from backroom.actions import action


class AlarmAdmin(admin.ModelAdmin):
    readonly_fields = ["status", "person"]
    row_actions = object_actions = ["take"]
    status_labels = {"status": {"new": "danger", "taken": "warning"}}

    def has_take_permission(self, request, obj=None):
        allowed = self.has_change_permission(request, obj)
        return allowed and (obj is None or obj.status == "new")

    @action(description="Take", permissions=["take"])
    def take(self, request, alarm):
        # Two people may press this at once. Only one of them changes a row here.
        new = self.model.objects.filter(pk=alarm.pk, status="new")
        if not new.update(status="taken", person=request.user):
            self.message_user(request, "Someone was faster.", "WARNING")
            return
        live.changed(alarm)  # update() tells nobody by itself.
        self.log_change(request, alarm, "Taken.")
        self.message_user(request, "It's yours.")
```

If the step needs a reason or a date, the method answers with a form and status 422:
`docs/guides/actions.md`, "What happens next".

## 4. Patterns

Each is in an example project that runs, with tests. Find the problem here, read the page in
`docs/examples/` for the names, then **read the code** in Backroom's repository, under
[`examples/`](https://github.com/vvangelovski/django-backroom/tree/main/examples). It isn't in the
installed package. Take the idea, not the file.

| Problem | Pattern | Where |
| --- | --- | --- |
| Several companies in one admin | `visible_to()`, as above | `helpdesk`: `tickets/models.py`, `admin.py` |
| Everyone sees only their own work | `get_queryset()`, and `get_readonly_fields()` for what they may only read | `rentals`: `CleaningAdmin` |
| A right for a whole branch of a tree | One function that asks whether anything above is theirs | `parks`: `may_change()`. `has_move_permission()` for dragging |
| Inlines inside inlines | A page for each level, `show_change_link` down, `get_object_links()` up, `response_post_save_change()` back | `courses`: `LevelAdmin` |
| Review before it's public | Change permission only while it's a draft. Another role publishes | `courses`: `OwnCoursesMixin` |
| A rule over all rows of an inline | `clean()` on the formset. Skip ticked `DELETE` rows | `rentals`: `SeasonFormSet` |
| A value that's worked out, unless someone typed one | `save_model()`, with a message that says so | `rentals`: `BookingAdmin` |
| A record nobody may change afterwards | No permission once it's signed, and `save()`, `update()` and `delete()` refuse. A correction is a new record | `coldchain`: `Report`, `ReportAdmin` |
| Notes that stay as written | An inline that can be added to but not changed. Set the author in `save_formset()` | `coldchain`: `NoteInline` |
| Bulk actions with a name in them, such as "Give to Ana" | `get_actions()` with `functools.partial` | `rentals`: `CleaningAdmin` |
| Private uploads | No public address. A view that checks, and sends them as a download | `helpdesk`: `attachment()` |
| A copy with everything in it | One function in a transaction, called by a button | `courses`: `copying.py` |
| Things arranged in a tree | django-treebeard, with a rule in the manager's `move()`, so dragging follows it too | `coldchain`: `PlaceManager` |
| Photos in an order | An inline with `gallery = True` | `parks`: `PhotoInline` |
| A control room | A home page part with a template of its own | `coldchain`: `Board` in `charts.py` |
| A chart in a form that keeps up | A frame that's loaded again | `coldchain`: `live_chart()` |
| Trucks on a map | A page from `get_urls()`, with a small script | `coldchain`: `TruckAdmin.map_view()` |
| Millions of rows | An index for each filter and sort order, a paginator that doesn't count, no `date_hierarchy` | `coldchain`: `ReadingPaginator` |
| An export that takes minutes | A job that says how far it is. Text that starts with `=`, `+`, `-` or `@` gets a `'`, or a spreadsheet runs it | `coldchain`: `exports.py` |
| Cards on a board, notes without saving, totals as you type | `jobs/turbo.md` | `shop`: `desk/` |

## 5. When a pattern is missing

1. Is there a `ModelAdmin` hook for it? They all work here: `get_*`, `has_*_permission`,
   `save_*`, `response_*`, `formfield_for_*`.
2. Would a page of its own be clearer than a form bent into shape? `docs/guides/templates-and-scripts.md`.
3. Is it for people who aren't staff? With an account they can work in it too: a site of your own with
   `has_permission()` and `login_form`, `page_labels` for their words, a smaller menu. All in
   `docs/guides/apps.md`. Pages for strangers are ordinary Django views.

## Before you call it done

- Log in as each role, on the width of a phone too, and do that role's day from start to end.
- As the lowest role, open another's object by its address, and send another's number in a form.
- Open two windows and change the same object. Press the same button in both.
- `manage.py check`, and `check --deploy` before it goes live. Then `docs/guides/deploying.md`.

Tell the user how to fill and start it, the accounts by role, what you assumed, and what isn't
there yet.
