# Security

Found a hole? [Report it privately](https://github.com/vvangelovski/django-backroom/security/advisories/new).
Only the maintainer sees the report. Please don't open an issue for it, because everybody can read those.

What helps:

- The versions of Backroom and Django, and the package if it takes one, such as django-import-export.
- What somebody can do with it, and what they need for that: nothing, a login, or a certain permission.
- The steps, or the smallest `ModelAdmin` that shows it. Use made-up data and a site of your own.
- Whether Django's own admin does the same.

One person looks after Backroom, so there's no promise about how fast an answer comes.

## Which versions get corrections

Only the newest one [on PyPI](https://pypi.org/project/django-backroom/), which is a beta for now. A correction comes as a
new version, not as a patch for an older one. [The changelog](docs/project/changelog.md) says who should update soon.

Backroom also runs on versions of Django that no longer get security corrections themselves. It can't make up for that.

## What belongs here

The package, with the skill for coding agents that comes in it, and the examples. Also a hole in
[a library that Backroom ships](src/backroom/static/backroom/vendor/README.md), such as Turbo or Trix, if it can be
used through Backroom: then a new version of Backroom has to bring the corrected one.

For a hole in Django itself, write to [Django](https://docs.djangoproject.com/en/stable/internals/security/). For one in
another package, write to those who make it.

## Known, and not a hole

- The names and passwords in the examples are public. They're for your own computer.
- An action in a list runs for everyone who can see that list, unless it names a permission. Whoever may change users can
  make themselves a superuser. Both are Django's rules, and [the guide about access](docs/guides/access.md) shows how to
  be stricter.
- HTML from the rich text editor isn't cleaned. That and more is in [what isn't checked for
  you](docs/guides/access.md#what-isnt-checked-for-you).
