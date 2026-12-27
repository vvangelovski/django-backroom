# Roadmap

Moving from Django's admin should take one line, and later upgrades of Django shouldn't break it.
That's what decides what goes in.

## Before 0.1.0

The features stay as they are while we check what happens to existing projects. If you open an order, change its
delivery date and save, everything else in the order and its lines should stay as it was. Your own rules about who
may change it should still apply. So this comes first:

- **Saving:** compare what Backroom and Django's admin store, also when a form has mistakes, a list edits several
  rows or [two people work on the same object](../guides/forms.md#when-two-people-edit-the-same-object).
- **Upgrades:** try existing admin classes, widgets and [packages](../guides/packages.md) from one version of Django
  to the next, on the pages that [Django still draws](../guides/moving-over.md#pages-with-templates-of-your-own) as
  well as on Backroom's.
- **People, and not only simulated ones,** use it on a project they know. We note where they get stuck, what changes
  unexpectedly, and whether they can switch back.
- **Translations:** someone who speaks the language reads each of them, German, Spanish, French, Dutch and Hebrew,
  on the pages where they appear.
- **What still differs** is written down, for [moving over](../guides/moving-over.md),
  [older versions of Django](../guides/older-django.md) and going back.

A fault in something that's already there gets fixed, also if it's in a part that isn't getting new features. The
[changelog](changelog.md) says what was fixed, and who should update soon.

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

## Ideas without a date

Up to 0.1.0b8, this page planned six additions for 0.1.0 that [django-unfold](../guides/from-unfold.md) has. They
aren't part of 0.1.0 any more, because each is one more thing to keep working with every version of Django. None has
been started:

- **Rows to drag in any list.** It works in [inlines](../guides/inlines.md#rows-that-can-be-dragged),
  [galleries](../guides/pictures.md) and [trees](../guides/lists.md#trees).
- **Inlines inside inlines.** Instead, give the middle model [a page of its own](../examples/courses.md).
- **Datasets:** the list of another model on an object's page, with its own search, filters and actions.
- **More kinds of filters,** such as a slider, and choices that are always in sight.
- **More parts for the home page,** such as progress bars, and use of them on pages of your own.
- **A language switcher** in the menu.

These have no date either:

- **A calendar** for appointments, shifts and bookings, with a column for each person or room.
- **Lists:** keep the ticks when sorting or turning the page, and show the number of results above the list too.
- **Actions** that need no ticked rows. For now, [a link above the list](../guides/moving-over.md#look-at-your-bulk-actions)
  does that.
- **Small comforts:** paste a time, drag rows near the edge of a phone's screen, larger places to tap, more room for
  long labels in charts, and a sign on every page while you impersonate someone.
- **More languages.**

A project that can't do its work without one of these would be a reason to look at it again.

## What we won't do

- **Use Django's admin templates or scripts,** or jQuery. Not having them is the point.
- **Ask you to inherit from a class of ours.** Extras are plain attributes that Django's admin
  ignores.
- **Add special code for every package.** One gets it if many projects use it and it breaks
  without. For the others, [the guide](../guides/packages.md) says what to write.
