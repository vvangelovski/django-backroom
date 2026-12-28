# Changelog

## 0.1.0b10

2026-12-28. A small one. Nothing here changes what is saved, and there are no new migrations. Look before you update if
this fits:

- **Your own styles count on where the title is,** such as `#main > h1`. The title used to be directly inside `#main` on
  most pages, and now there's an element around it. Use its class,
  [`br-page-header`](../guides/styling.md#a-strip-behind-the-title), instead.

New:

- [`SIDEBAR_COLOR`](../guides/look.md#a-coloured-sidebar): a sidebar in a deep shade of your brand colour, or in another
  colour, with everything in it readable in both themes. Without it, nothing looks different.
- `br-page-header`, a class for the top of every page, for styles of your own.
- The package names the licences of what comes with it from others, beside MIT: BSD-2-Clause, ISC, OFL-1.1, Apache-2.0
  and 0BSD. Their texts were already in it, and nothing has changed in what you may do with it.
- [A security policy](https://github.com/vvangelovski/django-backroom/security/policy): how to report a hole privately,
  and which versions get corrections.

Fixed:

- In a very low window, such as a page zoomed in to 400% or a phone on its side, "Run" could be out of sight after
  ticking rows. The bar now takes a second or third line where it needs one.

## 0.1.0b9

2026-12-27. Some faults could save a wrong date, or undo someone else's change. Update soon if one of these fits:

- **You're on 0.1.0b8 and someone uses Firefox:** a year typed with two digits was saved as it was typed, so 01/02/26
  became the year 26 instead of 2026. That came with 0.1.0b8.
- **Someone's browser has date boxes that don't follow the language it asks pages for,** such as Chrome in English that
  asks for German pages first, or on a computer set to another region. A typed date could be saved with its day and
  month swapped: 5/6/2027 as 6 May instead of 5 June. The box turned the date around on leaving it or saving. It now
  keeps what the box showed. Reading 1/5/2027 without zeros and pasting follow the box as well.
- **Two people edit the same objects:** saving a second time could undo the other's change without a word. It happened
  if they saved while you had the page open, and yours then came back for another reason: a mistake in a list you edit,
  a permission you lost meanwhile, or the question about removing your own access. In the first two, that included
  boxes you never touched. Now those keep what they saved, and you're asked about what you both changed.

There's nothing to do before you update, and there are no new migrations. Updating doesn't repair values that were
already saved wrongly. To find the years, filter for dates before the year 100. A swapped day and month can't be told
from a right one.

New:

- [Going back to Django's admin](../guides/going-back.md): what to prepare before you switch, the steps, and what
  happens to forms that are open meanwhile.
- The most important browser tests also run in Firefox and WebKit now.

Fixed:

- *Look up* and the add button of a form of your own, if its widget names the site, as in
  `ForeignKeyRawIdWidget(rel, admin.site)`. With both admins side by side, they opened Django's list inside Backroom's
  page, and choosing a row there did nothing. Nothing wrong was saved.
- In Firefox, saving with Enter right after typing a year sent the date from before it, and a date pasted into a date
  box was ignored.
- In all browsers, Shift made a date box forget what was typed without zeros, such as 1/5/2027. Shift is part of
  the slash on many keyboards.
- Enter in the search for everything waits for the answer. If someone pressed Escape or clicked beside the search
  meanwhile, the page still opened. The same in a box that looks something up, where it could choose the first result.
- After removing a new row, the links in the list of mistakes above the form could lead to another row. Those of
  the removed row are gone now.
- A window that stays open all day kept old pages in memory, one for each time someone removed a row from a form
  or left a pop-up with the browser's Back button.
- On a phone, Escape closed the menu behind the search for everything, and left the search open.
- For screen readers:
  - A box that looks something up didn't say that it was wrong, neither after a mistake the server found nor for text
    that names nothing. Now it does, and the message is read out with it.
  - The mistake and the help of a field with several parts, such as a date with a time or radio buttons, weren't tied
    to it. The same for the help of a field in a table of rows.
  - A pop-up had no name until its page had loaded.
- Check `backroom.W006` asked for `psycopg` or `redis` where it was installed and only failed to load, such as
  `psycopg` without PostgreSQL's client library. Its hint now says what went wrong.

## 0.1.0b8

2026-12-27. **Saving a form or a list could change values that nobody touched.** Our tests now compare the whole
database before and after saving, beside Django's admin, and found these. Update soon if you have one of these:

- **`USE_THOUSAND_SEPARATOR` and localized numbers,** in languages that write a thousand as 1.000, such as German or
  Dutch. A whole number of -1000 was saved as -1, and other thousands were refused. A number with decimals that was
  given `forms.NumberInput` went from 1.234,567 to 1234567. That one needs a number from 1,000 up that shows
  exactly three decimals, and doesn't happen in the box that Django itself gives a localized `DecimalField` or `FloatField`.
- **A PostgreSQL `ArrayField` of `TextField`:** an item with a comma was split in two, and one with several lines lost
  its line breaks. These have a box for each item now, as the others do.
- ***Save as new* with two inlines of one model:** rows of the second one were copied twice if it had `per_page`, and
  its files were left out.
- **`list_editable` with a `TextField`:** saving the list rewrote the line breaks in all of its rows.
- **Dates before the year 100:** they moved to this century or the last one, such as 0026 to 2026, when anything on
  their page was saved. Only a year typed with two digits is completed now.
- **A date field with `input_formats` of its own,** such as `["%d.%m.%Y"]`: it refused every date.

There's nothing to do before you update, and there are no new migrations. Updating doesn't repair values that were
already saved wrongly.

New:

- [The sidebar folds](../guides/look.md#a-narrow-sidebar) to a strip of icons, which leaves a list more room. In a window less than
  1024 pixels wide it starts that way.
- [`manage.py backroom_audit`](../reference/audit.md) lists every page of every model, whether Backroom or Django's admin draws it,
  and why. It can write JSON too, to compare before and after an upgrade.

Fixed:

- Text with several kinds of line breaks got one kind for all of them, and so did all the items of an `ArrayField`.
  Now text that nobody changed keeps each one, and so does each item, also if another one is added, changed or moved.
- A date pasted over one that was just typed was replaced by the typed one on leaving the box or saving.
- A list could open at its top after a save, if a picture in it was still loading when the row was clicked.
- In a box that searches, a click with the right or the middle button chose the result under it.

## 0.1.0b7

2026-12-26. Some faults of earlier versions could lose data. Update soon if you have one of these:

- **[django-treebeard](../guides/lists.md#trees) and a `get_deleted_objects()` of your own** that says what may not
  be deleted: rows it protects could be deleted all the same.
- **A PostgreSQL `ArrayField`** where people type several values with commas: they were stored as one.
- **Your own version of Django's box with two lists,** or django-sortedm2m's on a model without a `ModelAdmin` class or in
  a pop-up: saving could drop what was chosen.
- **Translated texts,** such as django-parler's, or others from another table, that two people edit at once: one
  person's change could be lost.
- **Your own boxes with Select2:** *Edit* beside one could open the object chosen before.

There's nothing to do before you update, and there are no new migrations. Afterwards, run `manage.py check`: it finds
more than it did.

New:

- Backroom is translated into Dutch.
- [An app for everyone](../guides/apps.md): a guide for an admin that isn't only for staff.
- [`page_labels`](../guides/apps.md#words) gives a form's heading, buttons and links other words, or leaves them out.
  `@action(primary=True)` makes a button the main one, and `get_add_buttons()` adds some to the page to add an object.
- `backroom/card.html` for pages like the one to log in, and `backroom/plain.html` for pages without the menu.
- [`SIDEBAR_TOOLS`](../reference/settings.md#sidebar_tools) takes the search or the theme out of the menu, and
  `SIDEBAR` can return `False` for no menu. [`LIVE_IDLE`](../reference/settings.md#live_idle) changes the 15 minutes
  after which an open page stops.
- The menu shows the first name instead of the user name, as Django's admin does.
- A guide to [moving over from django-unfold](../guides/from-unfold.md). The guides also say more about
  [middleware](../guides/moving-over.md#middleware), [tests](../guides/moving-over.md#your-tests),
  [filters with a box for text](../guides/lists.md#a-box-for-text) and [more packages](../guides/packages.md#other-packages).
- A change someone else made to a text in another table, such as django-parler's translations, is kept like
  one to the object itself, if you left that text alone. If you both changed it, you're asked. It was lost, and
  the message could say that it was kept.

Fixed:

- `title` in the `extra_context` of a form or a delete page replaces the heading, as in Django's admin. The object's name
  was still added to it. On a form it's now a line below, where `subtitle` puts something else and `None` nothing.
- `PermissionDenied` in a page of your own shows the same page as elsewhere, with the menu. It was a bare "403 Forbidden".
- Headings and numbered lists anywhere on a page of your own have our look, and a `br-message` with a `<p>` in it is as
  high as others.
- With [django-treebeard](../guides/lists.md#trees), a `get_deleted_objects()` of your own was given everything
  inside the row as well. One that looks there itself found nothing left to forbid, and the rows were deleted.
- "red, blue" typed in a box of a PostgreSQL `ArrayField` was stored as one item. It's two, as in Django's admin.
- Someone who may change an inline of a one-to-one relation, but not add to it, couldn't save an object without one.
- A log-in page that a package sets on `admin.site`, such as django-google-sso's, was left out, without a warning.
  The same goes for the other [templates of a site](../reference/adminsite.md#options-of-the-site).
- A project's own version of Django's box with two lists was a plain list, where one click replaces every choice.
- *Edit* beside a box of your own that uses Select2 led to what was chosen before.
- **Choose File** of django-filer led away from the form. Its styles also hid the menu, as those of other packages could.
- A filter with a box for text only offered "All", or was marked as being in use when it wasn't.
- `manage.py check` only looked at the first of the models that are registered without a `ModelAdmin` class. For the
  others, it didn't say that a box can't work here (`backroom.W008`). One example is django-sortedm2m's, which
  loses rows when the form is saved.
- `django_pages = ["form"]` also counts in pop-ups. They showed Backroom's form, where such a box lost rows.
- If `django_pages` is inherited, `backroom.W004` says what a page leaves out of a class below the one that sets it.
- After two people changed the same object, the message says which boxes to check, if an inline has some that
  aren't fields of its model. It sounded as if the other person's changes there were kept.
- django-reversion's pages for bringing back a version or a deleted object were empty if the form is left to Django.
- A project's own subclass of a django-autocomplete-light widget was a box that did nothing.
- An admin class with `typing.Generic` as its first base, and one of the [packages](../guides/packages.md) that
  Backroom has pages for, such as django-solo, stopped the site from starting.

## 0.1.0b6

2026-12-25. Some faults of earlier versions could lose data. Update soon if you have one of these:

- **`save_as` and an inline with `per_page` or `lazy`** whose model extends another one that isn't abstract:
  *Save as new* moved rows from the original to the copy.
- **A PostgreSQL `ArrayField`** shown with a box for each item: saving dropped items that its boxes couldn't show.
- **Rich text** made elsewhere: editing it turned underlining and some headings into plain text.
- **A `get_deleted_objects()` of your own** that says what protects an object: it could be deleted all the same.

The three names from before 0.1.0b3 that still worked, with a warning, are gone. If
`manage.py check` shows `backroom.W007`, rename `detail_actions` before you update: without the new name, the
buttons disappear.

| Before 0.1.0b3 | Now |
| --- | --- |
| `detail_actions` on a `ModelAdmin` | [`object_actions`](../guides/actions.md) |
| `backroom.hints.changed()` | [`backroom.live.changed()`](../guides/instant-updates.md#what-sends-the-news) |
| `backroom.widgets.Picker` | [`backroom.widgets.TwoListSelect`](../reference/widgets.md) |

New:

- [Pictures](../guides/pictures.md): `gallery = True` shows an inline as a grid to drag. People can drop a
  whole folder, crop, turn and straighten a picture, choose the point that matters, and work through
  missing alternative texts. Large photos can be made smaller before they're sent.
- Every file field takes files that are dropped or pasted, and chosen files are still there when something
  else in the form needs correcting.
- [Trees](../guides/lists.md#trees). The lists of django-treebeard and django-mptt are Backroom's own
  now: branches that open, rows to drag or to move with the keyboard, *Undo*, and a history of moves.
  They were Django's until now. To keep that, set `django_pages = ["list"]`.
- Before deleting a node of django-treebeard, the page counts what's inside it, which goes too. It
  can't be deleted if something inside it may not be.
- Five more [example projects](../examples/index.md), each filled by one command and with an account for each
  role: [a help desk](../examples/helpdesk.md) with several clients in one admin,
  [holiday rentals](../examples/rentals.md), [online courses](../examples/courses.md),
  [a parks guide](../examples/parks.md), and [a cold chain](../examples/coldchain.md) with a live
  control room, trucks on a map and millions of readings.
- The skill for coding agents can [start a new project](../guides/coding-agents.md#start-a-new-project). It
  has the order of steps, and patterns for roles, several clients, approval and nested content.
- Maps have *Undo*, a line can go on from its end, and the text box takes a whole GeoJSON file.
- Coming back to a list after a save puts it where it was, so the next row is at hand.
- [`has_move_permission()`](../guides/lists.md#trees) says who may move the rows of a tree, if that's not
  everyone who may change them.

Changed:

- The example projects are in one folder now, `examples`, with shorter names: `examples/shop`, `maps`,
  `helpdesk`, `rentals`, `courses`, `parks` and `coldchain`. The shop still runs with `python manage.py`.
- Ticking an inline row that has things of its own, such as a section with lessons, asks first and
  says [what else would go](../guides/inlines.md#rows-with-things-of-their-own).
- After two people changed different fields, the message says that both changes were kept.
- Enter in the last row of an inline starts the new one at its first empty field, not in the same column.
- *Show* on the notice that something changed opens a new tab while there's something unsaved.
- A stored file is named without its folder in lists and read-only fields.

Fixed:

- *Save as new* took rows away from the original and gave them to the copy. That happened to the rows of an
  inline with `per_page` or `lazy` that weren't on the page, if their model extends another one that isn't abstract.
- If an entry of `SIDEBAR` leads to a page below another entry's address, only the closest one is marked as
  the current page.
- On paper, a chart as wide as the screen was cut off, and the bars of finished tasks were printed too.
- After moving a row of a tree with the keyboard, the focus was gone. Now it's on the row.
- `manage.py check` said that `ordering_field` isn't in `fields` (E005) if it stood on one line with another.
- What someone typed was lost if the project led to another page during a save, such as one that
  asks for the password again. Now the form [stays as it is](../guides/forms.md#a-save-that-cant-get-through)
  and links to that page.
- Backroom's own variables, such as `sidebar` and `opts`, reached every page in the admin and could
  replace those of a package, such as django CMS. Now only pages that extend `backroom/base.html` get
  them, also if they're made with `render()`.
- Saving a form dropped items of a PostgreSQL `ArrayField` that its boxes couldn't show, without saying so:
  one that's no longer among the `choices`, and an empty one. Now they're shown, and as in Django's admin, one that
  isn't allowed is named instead of saved.
- Drop-downs, search boxes, two-list pickers and the like also show a stored value that isn't offered any more,
  and saving asks for another. Before, it got lost, as it does in Django's admin.
  [More about this](../guides/forms.md#choosing-related-objects)
- In a filter with several choices, clicking a choice's name closed the filter and ticked nothing.
- A list with the other side of a `OneToOneField` in `list_display` was a server error.
- A project's own files under `static/admin/` were left out of the page. Now only Django's are.
- If a project's own `get_deleted_objects()` said that something protects an object, the page before
  deleting didn't, and the object could be deleted.
- Someone who may only look at a [rich text field](../guides/forms.md#rich-text) saw its HTML tags. Now
  it's the text without them, in lists too.
- The list of mistakes above a form left out those about an inline as a whole, such as "Please submit at
  least 1 form."
- In the dialog that moves a row of a tree, choosing where to put it caused an error in the browser's console.
- On a phone, the arrow that opens a row was cut off in lists without boxes to tick.
- [Live updates](../guides/live.md) answered with an error in projects with django-hijack.
- Editing a [rich text](../guides/forms.md#rich-text) turned headings of other levels, underlining and raised or
  lowered text into plain text. They stay now, and the form says so if there's something it can't keep.
- In rich text, a pasted picture from someone's own computer left a broken one behind, and an address that
  can't be one became a link.
- On a map, a shape with too few corners or with heights was a server error. The arrow keys moved a corner
  back to a slightly different place.
- A message about someone else's change listed the coordinates of a shape, and named a login as a change.
- The login page said that nothing was saved, though the page had only asked for news.
- After a row of a tree was dragged, its handle no longer worked with the keyboard.
- In a two-list picker, the second of two quick taps was lost.
- With the keyboard, what's reached in a list could be hidden under a column or a bar.
- An empty cell in a table on the home page said "None".
- A form that was sent back with mistakes just after an upgrade could lose what was typed, if only some of
  Backroom's scripts were new.

## 0.1.0b5

2026-12-25. If you use django-admin-sortable2, have `USE_TZ = False`, or have secrets such as API tokens in your forms, update
from any earlier version: faults with these are in all of them. Nothing in your project has to change.

**If you set something on the site after calling `site_urls()`,** such as `site.has_permission`, update
too: it had no effect, so a rule set there let people in.

Fixed:

- What a project sets on its `AdminSite` or a registered `ModelAdmin` after `site_urls()` counts now, as in
  Django's admin: `has_permission`, `site_header` and the like.
- Logging out leads to `LOGOUT_REDIRECT_URL`, if you set it.
- The pages before deleting said "This can't be undone", and what would be left without a link, even if
  the project's own `delete_model()`, `delete_queryset()` or `delete()` does something else.
- Boxes for addresses in a wide inline were too narrow to read.
- A text field shown in a box for numbers made its form a server error.
- A subclass of `ForeignKeyRawIdWidget` lost its own `label_and_url_for_value()`, with what it fetched
  ahead.
- Rows of a list with `SortableAdminMixin` from django-admin-sortable2 couldn't be dragged.
- A form that was open while someone else changed a [secret](../guides/access.md#secrets), such as an
  API token, put the old one back.
- With `USE_TZ = False`, *Today* and *Now* filled in the time of the person's computer. Now it's the
  server's, as with `USE_TZ = True`.
- A form that was open while someone moved a node of a django-treebeard tree put it back.
- A filter with its own `choices()` that picks one without being asked didn't say so above the list.
- Text boxes ignored their `rows`, buttons without a class looked like text, and line breaks in your
  own HTML left gaps in a form.
- [Live updates](../guides/live.md) answered with an error in projects with django-structlog, or other
  middleware that reads the session.
- If a permission rule of the project's failed while the menu was drawn, a refused page was a server
  error instead of a 403.
- The search box said that nothing was found if the search of a model failed. It says so now.
- `compare_admins.py` works with a first log-in backend that only knows about permissions, such as
  django-rules, and with django-hosts and django-scopes. It lists pages with the same fault together,
  stops if no page came from Backroom, and says how far it is.

New:

- Check [W009](../reference/checks.md#warnings) names scripts that use `django.jQuery`. W008 also
  looks at boxes that a package's model field brings.
- Check [E010](../reference/checks.md#errors) says so if another template engine, such as Jinja2, takes
  Backroom's templates.
- The guide to moving over says to [try it beside Django's admin](../guides/moving-over.md#try-it-beside-djangos-admin)
  first if your team uses the admin a lot, and what to try.
- The search with Ctrl K lists a record first if its name is just what you typed.
- An address such as `#lines-group` or `#id_price` opens [the tab](../guides/forms.md#tabs-and-folded-sections)
  that it's in.
- The log-in page links to `admin_password_reset`, if your `urls.py` has it, as Django's does.
- Links from `get_object_links()` to pages of the same object remember the list's filters.
- What to do about [django-better-admin-arrayfield](../guides/packages.md#django-better-admin-arrayfield), and
  about [django-guardian if django-grappelli is installed](../guides/packages.md#django-guardian-with-grappelli).
- Guides to [the debug toolbar](../guides/packages.md#django-debug-toolbar) and django-object-actions.
  [Older versions of Django](../guides/older-django.md) and [reusable apps](../guides/reusable-apps.md)
  have pages of their own.

## 0.1.0b4

2026-12-24. **The history no longer keeps old and new values,** unless you ask for it with
[`HISTORY_VALUES`](../reference/settings.md#history-values). It only says which fields changed, as
Django's does. Before, a secret in a field with an ordinary name could end up in it. If you used an
earlier version, [take the stored values out](../guides/access.md#values-that-are-in-the-log-already), or
set `BACKROOM = {"HISTORY_VALUES": True}` to go on as before.

If you turn it on, it leaves out more: secrets inside JSON, fields that only the form has, and
encrypted model fields.

[django-autocomplete-light](../guides/packages.md#boxes-that-search) and django-admin-autocomplete-filter
now work, with our search boxes instead of their own. Check
[W008](../reference/checks.md#warnings) names other boxes whose scripts need the jQuery of Django's
admin.

`SIDEBAR` can be [the path of a function](../reference/settings.md#sidebar). There's
[a guide for admins with a lot of jQuery](../guides/jquery.md).

Fixed:

- After saving a form on a page of a package or of your own, such as one that brings back a deleted
  object with django-reversion, the next page was written into the open one. Scripts with a
  top-level `const` or `let` then failed.
- Those pages of django-reversion now use a `form.html` for the app or the model.
- `classes` of a fieldset are in the page again, also in inlines.
- A list for several choices was only four lines high.
- With `HISTORY_VALUES`, tags were shown as in the code.
- `compare_admins.py --save` failed for models with django-taggit's tags. It also takes a superuser
  who is allowed into the admin now, and says what it can't see.

## 0.1.0b3

2026-12-24. Some names have changed, so that they can stay the same from 0.1.0 on. If you used
0.1.0b2, search your project for the names on the left.

These still work in the betas up to 0.1.0b5, with a warning:

| In 0.1.0b2 | Now |
| --- | --- |
| `detail_actions` on a `ModelAdmin` | [`object_actions`](../guides/actions.md) |
| `backroom.hints.changed()` | [`backroom.live.changed()`](../guides/instant-updates.md#what-sends-the-news) |
| `backroom.widgets.Picker` | [`backroom.widgets.TwoListSelect`](../reference/widgets.md) |

These have no effect any more. Nothing warns you about them:

| In 0.1.0b2 | Now |
| --- | --- |
| The class `br-button-delete` | [`br-button-danger-quiet`](../guides/styling.md#classes) |
| The class `br-actions` | [`br-form-buttons`](../guides/styling.md#classes) |
| The event `inline:added` | [`formset:added`](../guides/templates-and-scripts.md#scripts), which was already sent at the same moment |
| `"detail"` in the address of an object action | `"object"`, as in `reverse("admin:shop_order_action", args=["object", "refund", order.pk])` |
| The URL names `search`, `theme`, `session`, `logged_in`, `live` and `live_stream` | With `backroom_` in front. The addresses are the same |
| Our Stimulus controllers, such as `inline` and `unsaved` | With `br-` in front, also in their attributes: `data-inline-target` is now `data-br-inline-target` |

The last two were for our own use. With the prefix, a page or controller of yours can be called
`search` or `list` without taking the place of ours.

Also new: `br-up`, the link back above a title, is one of the
[classes that keep their names](../guides/styling.md#classes).

The skill for coding agents now has [a part for each job](../guides/coding-agents.md): moving, checking,
recipes, branding, templates, Turbo, upgrading, troubleshooting and packages. A script in it
[compares Backroom with Django's admin](../guides/coding-agents.md#check-that-nothing-was-lost), page
by page.

Long inlines with `per_page` now have the numbers of their pages, and not only **Previous** and
**Next**. A filter with a template of its own is drawn with it, unless its choices are ordinary links.
[Check I001](../reference/checks.md#notes) names such filters.

The history can do without old and new values: [`HISTORY_VALUES`](../reference/settings.md#history-values).
Eight more packages are [in the guide](../guides/packages.md#also-tried), with the lines for the button of
django-loginas and the languages of django-parler.

Fixed:

- **Saving a form unchanged could store something.** If an inline had a PostgreSQL `ArrayField` with
  a default such as `list` and an empty row at the end, each save added a row. The history said
  that such a field had changed.
- **A form with a field called `matches` couldn't be saved,** and with one called `method`,
  `dataset`, `target` or `elements`, some of the protection against losing your work was off.
- If the search failed for one model, for example because its database was down, the search box
  found nothing at all.
- The history kept passwords inside addresses, such as `imap://anna:password@example.com`. They're left
  out now. Those stored before are still in Django's log.
- A project's own subclass of `ForeignKeyRawIdWidget` had no button to look something up.
- Look-ups with few matches in a big table could be slow if the column they're sorted by has an index.
- A long help text made the head of a table in a form very tall. It opens with a click now. Tables and
  buttons that a project's own columns return have a style.
- With middleware that uses `request.session` after the view, live updates were a server error.
- A slug lost Greek letters with an accent.
- A field that depends on a group of choices stayed hidden if the group had only one.
- On a map, a `MULTIPOINT` with brackets around each point was misread if the first number was 0.

## 0.1.0b2

2026-12-24. The first version on PyPI.
