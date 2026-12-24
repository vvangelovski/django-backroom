# Roadmap

Moving from Django's admin should take one line, and later upgrades of Django shouldn't break it.
That's what decides what goes in.

## Built

Backroom isn't released yet. All of this is built and can be tried in the
[example project](../guides/example-project.md):

- The pages of Django's admin, drawn from the `ModelAdmin` classes you have, on Django 2.2 to 6.1.
- [Lists](../guides/lists.md) with coloured labels, rows that open, and filters for ranges, texts
  and several choices.
- [Forms](../guides/forms.md) with tabs, conditional fields and rich text, and
  [inlines](../guides/inlines.md) that can be dragged.
- A warning before two people undo each other's work, and
  [live updates](../guides/live.md) of what others do.
- [Buttons for one object](../guides/actions.md), a [home page](../guides/home-page.md) with
  figures and charts, and a [search box](../guides/search.md) for everything.
- [Maps](../guides/maps.md) for GeoDjango.
- [Support for packages](../guides/packages.md) that extend the admin.
- [A skill for coding agents](../guides/coding-agents.md).
- German, Spanish, French and Hebrew.

## Still open before the first release

- Someone who speaks each language reads the translations.
- People, and not only simulated ones, work with it.

## Later

Small things we know of and haven't done yet. None has a date:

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
