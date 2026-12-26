# Check a move or an upgrade

Four parts. The script does the first, and only you can do the others.

## 1. Compare every page with Django's admin

`scripts/compare_admins.py`, beside `SKILL.md`, opens the list, forms, delete page and
history of every model, with Django's pages and with Backroom's: as the superuser, as staff who may only view, as staff who may add
and change, and as staff with no permissions. It compares statuses, the rows and the count of
lists for filters, sort orders and a search, and which actions are offered.
**Run it before you delete old views and templates.** Django's pages need them too.

Run it from the folder with `manage.py`, in the project's environment, **on a copy of the
data.** It takes back what it does in the database, but the project's own code runs too:

```sh
SKILL="$(python -c 'import backroom; print(backroom.__path__[0])')/.agents/skills/django-backroom"
python "$SKILL/scripts/compare_admins.py"
python "$SKILL/scripts/compare_admins.py" --users ana ben  # real accounts with real groups, too
python "$SKILL/scripts/compare_admins.py" --save  # also saves objects unchanged
```

- **If middleware logs people in** (a proxy's header, a token), all four visitors are one, and "the same"
  proves nothing. Run it with settings that leave that middleware out.
- `--save` runs the project's `save()` and signals. First read whether they call other services.
- A thousand answers take one or two minutes, and heavy pages longer. It says how many there
  are as it goes. To repeat a part, name models at the end, such as
  `shop.Order`. It then looks at nothing else.
- Pages from `get_urls()`, imports and exports aren't opened. They're in part 2.

| It says | What to do |
| --- | --- |
| `DIFFERENT` | Find out why, for each. The known reasons are in `jobs/troubleshoot.md`. Anything else is a fault, in the project or in Backroom |
| `An error in both` | It was there before. Report it, and fix it only if asked |
| `Still Django's page` | Expected for each page W004 names, and for lists in `jobs/packages.md` that stay |
| `A superuser gets … instead` | A second step guards the log-in. Follow the message |

If a list has no rows, its forms weren't opened. Make an object of each model that matters.

For which pages are whose, and why, run `manage.py backroom_audit` (`docs/reference/audit.md`). It opens none.

## 2. Nothing from templates and packages was lost

A script can't see a missing button. Put the project as it was before the move beside it, with
Django's admin: `git worktree add ../before <commit>`, on another port and another copy of the data.
Then compare:

- [ ] every template of the project's that W003 or W004 named: its links, buttons, warnings, totals
- [ ] every installed package that has `templates/admin/` or an `admin.py`: what it adds to a
      list and to a form
- [ ] every filter that I001 names: open it, and compare what it offers
- [ ] each page from `get_urls()`: it opens, its form saves, and a mistake in it shows

```sh
find "$(python -c 'import django, pathlib; print(pathlib.Path(django.__path__[0]).parent)')" \
  -path '*/templates/admin/*' -not -path '*/django/contrib/*' -not -path '*/backroom/*'
```

## 3. Permissions and secrets

- [ ] Run each bulk action as someone who may only view. Those without `permissions=[...]` run
      for them, in Django's admin too. Report them. The same for an import: without
      `IMPORT_EXPORT_IMPORT_PERMISSION_CODE`, any staff member can
- [ ] As someone with few permissions, open a form with inlines they may only partly see, change
      a field and save.
- [ ] Change a secret, then look at the history: no value may show. Search for it with Ctrl K.
- [ ] If there's a second step to logging in: a password alone doesn't get in.

## 4. In a browser

With `DEBUG = False`, after `collectstatic`, on a port that nothing else uses. Locally,
`runserver --insecure` serves the static files then, but not hashed ones:

- [ ] **wherever people drag rows: drag one, and load the page again**
- [ ] **in every box that isn't a plain one: add a value, remove one, save.** Read the console
- [ ] a list and a form left open for a minute. Then read the server's log for errors at `/live/`
- [ ] one save, one mistake, one pop-up beside a related field, one new inline row
- [ ] **the object with the most inline rows: open it and save it.** Django refuses a form with
      more than 1,000 values, in both admins
- [ ] one search with Ctrl K as the superuser. Read the log for models it skipped
- [ ] each form with a script or styles of the project's. **Read the console:** "$ is not defined" means
      that a template of Django's admin brought jQuery (`docs/guides/jquery.md`)
- [ ] light, dark, and as narrow as a phone. The console stays clean, except for a 422 after a
      mistake

## Report

Say how many answers were compared and how many differed, each difference with its reason,
what's still Django's, what was broken before, and what you didn't test. Don't say that
nothing was lost if you skipped part 2.
