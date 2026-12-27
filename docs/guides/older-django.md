# Older versions of Django

Backroom runs on Django 2.2 and newer. For versions before 5.2, and for Python 3.8 and 3.9,
that's meant broadly:

- Backroom's Python tests run on every version from 2.2 on, and leave out what's missing below. Saving is
  also compared with Django's admin on 2.2 and 6.1. The browser tests of our own pages run on 6.1 only.
- Each push runs [the oldest and the newest version](https://github.com/vvangelovski/django-backroom/blob/main/.github/workflows/ci.yml).
  [All of them](https://github.com/vvangelovski/django-backroom/blob/main/.github/workflows/full.yml) run once a
  week and before each release.
- Django and Python no longer fix security problems in them, and we can't do that for them.
  Use them on the way to a newer version, not as a place to stay.
- A new feature may need a newer version. If keeping an old one would hold back the rest,
  we'll drop it.

What Django brought later is missing on the older ones:

- Before 5.2, `Script` doesn't exist, so `class Media` takes plain paths. Pages with a
  script of yours load in full.
- Before 5.1, `list_display` can't name a field of a related object, as in
  `"supplier__country"`, and users can't be added without a password.
- Before 5.1 with SQLite, [who has a form open](live.md#sqlite) isn't shown.
- Before 5.0, filters have no counts, and a few short texts that Django hadn't translated
  yet are in English.
- Before 4.2, there are no [instant updates](instant-updates.md). Pages ask every ten
  seconds instead.
- Before 3.2, `@admin.display` and `@admin.action` don't exist. Set
  `short_description` and the like on the function, as Django's documentation for your
  version says. Backroom reads both.
- Before 3.0, an object's history names changed fields as in the code, such as
  "unit_price", not by their label.

[Packages](packages.md#on-an-older-django) are also tested on Django 4.2, 3.2 and 2.2, in
older versions of their own. Maps are tested on 6.1 only.
