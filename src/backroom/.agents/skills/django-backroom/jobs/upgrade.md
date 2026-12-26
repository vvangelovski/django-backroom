# Upgrade Backroom, Django or Python

**One at a time,** each with its own commit, and the tests between them. To upgrade both, take
Backroom first: a new Django can need a newer Backroom, not the other way round.

## Before

1. Note the versions: `python -m pip show django-backroom django`, or `uv pip show`.
2. Run the project's tests, `manage.py check`, `manage.py backroom_audit --format json` and `scripts/compare_admins.py`, and keep the results.
   For each script and style of the project's, see what it does now. That's what you compare with after.
3. Find the files that build on Backroom:

   ```sh
   git grep -nE "backroom|br-[a-z]|_actions\b|_action['\"]|formset:|inline:|data-controller"
   ```

   The names to look for are in the changelog, below. This is only where to start.

   Then look for whole copies of our templates: files under `templates/backroom/` that don't
   extend ours.

## A new version of Backroom

1. **Install it. Then read `docs/project/changelog.md` beside `SKILL.md`,** which comes with the
   version you just installed, from the top down to the version you had. The version you installed can still be under "Not
   released yet".
2. For each table of old and new names, search the project for every name on the left, in Python,
   templates, styles and scripts. **A table says whether the old name still works.** Many that don't
   give no warning, such as a CSS class or a script event. So don't rely on the checks.
3. Rename them all, also those that still work with a warning.
4. Run `manage.py migrate`, `manage.py check` and the tests. To see the warnings about old names:
   `python -W default manage.py test`.
5. Compare each whole copy of a template with the new original, or better, replace it with a block:
   `jobs/templates.md`.
6. `collectstatic` when it's deployed. If the project has a copy of this skill, copy it again.

A changelog that starts later than the version you had means that you have to read the
[releases](https://github.com/vvangelovski/django-backroom/releases) too.

## A new version of Django

1. **See if Backroom supports it.** Its classifiers name the versions it's tested on:

   ```sh
   python -c "from importlib.metadata import metadata; print(*metadata('django-backroom').get_all('Classifier'), sep='\n')"
   ```

   If the new one isn't there, look for a newer Backroom. If there's none, tell the user before you
   go on.
2. Do the same for each package that extends the admin. `docs/guides/packages.md` says which hold
   Django back, and which versions go with an older Django.
3. Follow Django's own guide for the upgrade. Read its release notes under `django.contrib.admin`
   for `ModelAdmin` and its options, and those of forms and fields, which the admin's forms are made of. **Changes to admin templates, styles and scripts only
   matter for pages that W004 lists,** which are still Django's.
4. Those pages are the risk. If there are any, move them to Backroom before the upgrade, or open each
   one after it.

Most of the work of a Django upgrade is outside the admin. A green comparison of the admin says
nothing about the rest of the project.

## After

Run `scripts/compare_admins.py` as in `jobs/check.md`, and open in a browser: a page with a script
of the project's, one with a template of its own, and a form with inlines. Report the versions
before and after, what was renamed, and what still warns.
