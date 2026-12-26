# Roadmap

Moving from Django's admin should take one line, and later upgrades of Django shouldn't break it.
That's what decides what goes in.

## Built

All of this can be tried in the [example projects](../examples/index.md):

- The pages of Django's admin, drawn from the `ModelAdmin` classes you have, on Django 2.2 to 6.1.
- [Lists](../guides/lists.md) with coloured labels, rows that open, filters for ranges, texts and
  several choices, and trees whose rows can be dragged.
- [Forms](../guides/forms.md) with tabs, conditional fields and rich text, and
  [inlines](../guides/inlines.md) that can be dragged.
- [Pictures](../guides/pictures.md): galleries to drag, and an editor to crop and straighten.
- A warning before two people undo each other's work, and
  [live updates](../guides/live.md) of what others do.
- [Buttons for one object](../guides/actions.md), a [home page](../guides/home-page.md) with
  figures and charts, and a [search box](../guides/search.md) for everything.
- [Maps](../guides/maps.md) for GeoDjango.
- [Support for packages](../guides/packages.md) that extend the admin.
- [Skills for coding agents](../guides/coding-agents.md), for starting, moving, customising and upgrading.
- German, Spanish, French, Dutch and Hebrew.

## Still open before 0.1.0

- Someone who speaks each language reads the translations.
- People, and not only simulated ones, work with it.

What [django-unfold](../guides/from-unfold.md) has and Backroom doesn't, planned for 0.1.0 and not started yet:

- **Rows to drag in any list,** to put them in order. So far that works in inlines, galleries and trees.
- **Inlines inside inlines.**
- **Datasets:** the list of another model on an object's page, with its own search, filters and actions.
- **More kinds of filters,** such as a slider, and choices that are always in sight.
- **More parts for the home page** than figures, charts and tables, such as progress bars, and use of them on
  pages of your own.
- **A language switcher** in the menu.

## Later

None of this has a date. One larger thing:

- **A calendar** of our own, without another library: a model's objects by day, week and month, with a column for each
  person or room, and dragging to move them. For appointments, shifts and bookings.

And small things we know of:

- **Lists:** keep the ticks when sorting or turning the page, go back to the row that was edited,
  and show the number of results above the list too.
- **Actions** that need no ticked rows.
- **Forms:** paste a time, and show formatted text in the history as text.
- **Phones and 400% zoom:** larger places to tap, dragging rows near the edge of the screen, and
  more room for the bar of ticked rows.
- **Charts:** long values and labels that are cut or overlap.
- **Impersonating someone:** say so on every page.
- **More languages.**

## What we won't do

- **Use Django's admin templates or scripts,** or jQuery. Not having them is the point.
- **Ask you to inherit from a class of ours.** Extras are plain attributes that Django's admin
  ignores.
- **Add special code for every package.** One gets it if many projects use it and it breaks
  without. For the others, [the guide](../guides/packages.md) says what to write.
