# Inlines

An order's lines, a recipe's steps, a page's links: inlines edit them along with the object.
On top of what Django does, rows can be [dragged into order](#rows-that-can-be-dragged),
[a long list](#many-rows) comes in pages or [waits until someone opens
it](#rows-that-load-when-opened), an inline can be [a tab](#in-a-tab),
an inline of photos can be [a gallery](pictures.md#a-gallery), and
[the keyboard](#typing-fast) is enough to type in a whole delivery note.

{class}`~django.contrib.admin.TabularInline` and
{class}`~django.contrib.admin.StackedInline` work as they are, generic inlines
included. On a narrow screen a table turns into blocks.

```python
class OrderLineInline(admin.TabularInline):
    model = OrderLine
    autocomplete_fields = ["product"]
    ordering_field = "position"
    extra = 0
```

![Order lines in a table, each with a handle to drag it](../_static/screenshots/inline.webp)

`extra = 0` is worth setting. People can add rows with a button, and don't have to
wonder about empty ones.

## Rows that can be dragged

`ordering_field` names an integer field that stores each row's place. The field itself
isn't shown.

```python
class OrderLine(models.Model):
    ...
    position = models.PositiveIntegerField(default=0)
```

Rows are sorted by it, and numbered from 1 when someone moves one and saves. Until then,
rows with the same place, or none, keep the order they had. The field may be empty or
required. Each has a handle that works with
a mouse, a finger or the arrow keys.

![A lesson is dragged by its handle to the top of the list](../_static/screenshots/courses-moving.webp)

If you set `fields`, include the ordering field in it. A system check reminds you.
Someone who may not change the rows sees them in order, without handles.

## Many rows

```python
class NoteInline(admin.StackedInline):
    model = Note
    per_page = 20
```

This shows 20 rows at a time, with the numbers of the other pages below them. Moving to another page of rows leaves the form, so people
are asked to save first. It can't be combined with `ordering_field`, because a row can't
be dragged to another page. "Save as new" copies the rows of every page.

(rows-that-load-when-opened)=
## Rows that load when opened

A patient has visits, prescriptions, lab results and allergies, and nobody opens all of them
to correct a phone number. With `lazy = True`, the form opens without an inline's rows, and
they load when someone gets to them:

```python
class VisitInline(admin.StackedInline):
    model = Visit
    lazy = True
    tab = True
```

![An order whose lines are folded, with how many there are](../_static/screenshots/inline-later.webp)

In a tab, that's when the tab is chosen. (The first tab is open from the start, so put some fields in
one before it.) With `"collapse"` in `classes`, it's when the inline is
unfolded, and the number beside its name says how many rows there are. Otherwise it's when the
inline scrolls into view. What people typed elsewhere in the form stays.

It's off unless you set it, because a short inline is simpler to have on the page. This is what
it changed for an order in the example shop, whose lines each have a product to look up:

| Lines | Form with all of them | Form with `lazy` | Opening the lines |
| --- | --- | --- | --- |
| 100 | 0.4 seconds, 440 KB | 0.02 seconds, 23 KB | 0.3 seconds |
| 500 | 2.4 seconds, 2 MB | 0.02 seconds, 23 KB | 1.8 seconds |
| 2,000 | 10 seconds, 8 MB | 0.02 seconds, 23 KB | 9 seconds |

For a list that's long when it's opened too, add `per_page = 20`. Then opening it takes as long
as 20 rows do.

### What saving does

Rows that nobody opened aren't sent, and saving leaves them exactly as they are. They don't
count against {setting}`DATA_UPLOAD_MAX_NUMBER_FIELDS` either, the limit of 1,000 values that
makes Django refuse a long form. "Save as new" copies them as they're stored. If a form comes back
with a mistake in it, the inlines someone had opened are still open, with what they typed.

Your own code sees such an inline as a formset without rows and without changes:

- **Its `clean()` isn't called.** A rule about all rows, such as "the shares add up to 100", is
  checked only when someone opened them. If the rule also depends on a field of the object
  itself, don't make that inline lazy.
- **Don't add up a total from the formsets** in `save_related()` or `save_formset()`. Ask the
  database after saving, such as with `order.lines.aggregate(...)`. The same goes for `per_page`.

### When the rows are there from the start

On these pages `lazy` does nothing, so you don't have to think of them:

- the page to add an object
- an object without rows, or with fewer than `min_num`
- an earlier version from django-reversion
- an inline with a script that [expects a full page load](templates-and-scripts.md#scripts),
  because it would never see rows that come later. Mark it with `data-turbo` once it can

The browser's own search (Ctrl F) only finds rows that have loaded.

## In a tab

Set `tab = True`, or put `"tab"` in {attr}`~django.contrib.admin.InlineModelAdmin.classes`.
With `"collapse"` in `classes`, the inline is folded instead.

## Conditional fields and rich text

`conditional_fields` and `rich_text_fields` [work on inlines too](forms.md). Conditions
look at fields in the same row.

## Rows with things of their own

A section of a course has lessons, and they go when it does. The form doesn't show them, so
after someone ticks a section to delete it and saves, the form comes back once and says what else would be
deleted, such as "3 lessons". A box to tick confirms it.

Django has no inlines inside inlines. Set `show_change_link`, and give the lessons an inline on the
page of their section. [The online courses](../examples/courses.md) do that over four levels, with links back up.

## Limits and permissions

{attr}`~django.contrib.admin.InlineModelAdmin.min_num`,
{attr}`~django.contrib.admin.InlineModelAdmin.max_num`,
{attr}`~django.contrib.admin.InlineModelAdmin.can_delete` and the `has_*_permission()`
methods decide which buttons there are. If a row can't be removed, there's no button
for it. If that's because of the user's permissions, a line under the rows says so.

To require at least one row, set `min_num = 1` and have the formset check it:

```python
class OrderLineInline(admin.TabularInline):
    model = OrderLine
    min_num = 1

    def get_formset(self, request, obj=None, **kwargs):
        return super().get_formset(request, obj, validate_min=True, **kwargs)
```

## Typing fast

In a table, Tab goes from field to field and reaches the add and edit links last. Enter
goes to the same field in the next row, and in the last row adds another. So Enter never saves
an order that's only half typed. That takes the *Save* button.

## Scripts

When a row is added, Backroom sends `formset:added`, as Django's admin does. See [](templates-and-scripts.md#scripts).
