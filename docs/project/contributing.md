# Working on Backroom

## Get started

[Run the example shop](../examples/shop.md) first. With `pip install -e .`, a change
to Backroom's code shows up there when you reload the page.

The tests and the documentation run with [tox](https://tox.wiki), which makes an environment for
each. Use version 4.22 or newer:

```sh
pip install "tox>=4.22"
tox -e django61,lint,docs
```

Those three are a good check before a commit, and need nothing else. On each push, CI also runs
the oldest Django, the browser tests, and the packages on Django 5.2. All versions run once a
week and for each release. To run them sooner, start *All versions* under *Actions* on GitHub, or
run `git push -f origin HEAD:full-tests`.

Once a week, *Django's development version* runs as well. It's a workflow of its own, so that it can
fail without holding up a release. A failure there is something to fix before Django's next version.

For one test while you work, there's no need for tox:

```sh
python manage.py test tests.test_forms --exclude-tag e2e
```

## Tests

| Command | What it does |
| --- | --- |
| `tox` | Everything, except what says "not part of `tox`" below. It needs all versions of Python from 3.8 on |
| `tox -e django61` | The Python tests on one version of Django |
| `tests_upgrade/journey.sh` | One shop and one database through every version of Django, in a browser. Not part of `tox` |
| `tox -e goingback` | A small project goes from Django's admin to Backroom and back, until the package is gone, on one database and with processes of its own. Takes less than a minute. `tox -e goingback -- --django "5.2.*"` tries another Django, and `--keep` keeps the files |
| `tox -e cleaninstall` | The wheel in an empty environment: its files, the ordinary work, and what happens without Pillow or Redis. `tox -e cleaninstall -- --django "5.2.*" --python python3.10` tries another pair. Needs `redis-server` for its last part |
| `tox -e e2e` | The example shop in a real browser, with Playwright |
| `tox -e axe` | [Accessibility](#accessibility): looks for mistakes with axe-core, on the most important pages. Needs Node |
| `tox -e long` | One page that stays open for 50 rounds from a list to a form and back. What listens, runs or is held has to stay the same. `E2E_LONG_REPORT`, a path, gets the numbers, also of the memory. Not part of `tox`: a short version is in `e2e` |
| `tox -e roundtrips` | [Round trips](#round-trips): saves forms and compares the whole database, beside Django's admin. `roundtrips22` does so on Django 2.2 |
| `tox -e properties` | Round trips with [values that are made up](#made-up-values): numbers, line breaks and dates |
| `tox -e helpdesk` | The [help desk example](../examples/helpdesk.md): who may see what, also in a browser |
| `tox -e examples` | The [holiday rentals](../examples/rentals.md), the [online courses](../examples/courses.md) and the [cold chain](../examples/coldchain.md) |
| `tox -e gis` | Maps, and the [parks example](../examples/parks.md). Needs [GeoDjango's system libraries](../examples/maps.md#start-it) |
| `tox -e postgres` | [Instant updates](../guides/instant-updates.md), and round trips with arrays, ranges and the like. Needs a PostgreSQL, named by variables such as `PGHOST`, and a Redis at `REDIS_URL`. Not part of `tox` |
| `tox -e packages` | The [packages](../guides/packages.md) that Backroom has pages for. `packages22` to `packages60` do so on older versions of Django, and `packagesmain` on the next one |
| `tox -e screenshots` | Retakes the pictures in these pages, also the moving ones. Needs GeoDjango's libraries. Not part of `tox` |
| `tox -e coverage` | Which lines no test runs, with all of the above on one version of Django. Fails under 92%. Not part of `tox`, because it needs PostgreSQL, Redis and GeoDjango's libraries |
| `tox -e lint` | [Ruff](https://docs.astral.sh/ruff/) for Python, and [djLint](https://djlint.com) for the templates. To fix Python: `ruff check --fix . && ruff format .` |
| `tox -e scripts` | [Biome](https://biomejs.dev) for JavaScript and CSS, and the tests of the scripts. Needs [Node](https://nodejs.org) 22 or newer, see [below](#scripts-and-styles) |
| `tox -e docs` | Builds these pages. A broken link is an error |

Before the first browser test, run
`tox -e e2e --notest && .tox/e2e/bin/playwright install chromium`. To use a Chromium you have
already, put its path in `E2E_CHROMIUM`.

### Other browsers

`E2E_BROWSER` chooses the browser for all browser tests: `chromium`, which is the default, `firefox` or `webkit`.
CI runs all of the tests in Chromium, and those that matter most in the other two. After changing a script that has a
hand in typing or saving, try the others yourself. Install them once for each environment:

```sh
tox -e e2e,roundtrips --notest
.tox/e2e/bin/playwright install --with-deps firefox webkit
.tox/roundtrips/bin/playwright install --with-deps firefox webkit
```

The tests with the tag `browsers` are the ones that matter most: saving, dates, numbers, looking things up, going back
and forth, and small windows. They take one to two minutes in each browser, whose name is behind that of each test:

```sh
E2E_BROWSER=firefox tox -e e2e,roundtrips -- --tag browsers
```

All of them take ten to fifteen minutes, with `E2E_BROWSER=firefox tox -e e2e` and `E2E_BROWSER=firefox tox -e roundtrips`.
tox installs the package as it is at that moment, so run it again after a change, or run `pip install -e .` in its
environment.

A test for all browsers doesn't ask for permission to use the clipboard, which only Chromium knows. `self.copy()` puts
something on it, and `ControlOrMeta+v` pastes it. WebKit here is the engine of Safari, not Safari itself: try that on a
Mac or an iPhone.

The settings of these are in `pyproject.toml`, and Biome's in `biome.jsonc`.

GitHub measures the coverage after each push to `main` and sends it to
[Codecov](https://app.codecov.io/gh/vvangelovski/django-backroom). What it doesn't count, or
shows as missed, is mostly for older versions of Django. Those have tests of their own, one
environment for each version.

## Accessibility

`tests/e2e/test_accessibility.py` works with the keyboard alone: from logging in to a saved order, in a small window,
zoomed in, and with rows that come and go. At each stop of Tab it checks that the focus can be seen. It runs in all
browsers. After changing a widget or a script that moves the focus, add to it.

`tox -e axe` looks at the most important pages with [axe-core](https://github.com/dequelabs/axe-core), in the version
that `package.json` names. Nothing of it gets into the package. To read what it found, and what it couldn't decide:

```sh
E2E_AXE_REPORT=/tmp/axe.json tox -e axe
```

`UNDECIDED` in `tests/e2e/test_axe.py` has what it can't decide and why that's fine. Don't leave out a whole rule there.

### With a screen reader

Neither can tell whether a page makes sense when it's read out. Before a release that changes forms, someone should
try this, with [NVDA](https://www.nvaccess.org) and Firefox on Windows, or with VoiceOver and Safari on a Mac. Start the
[example shop](../examples/shop.md), and write down what you hear at each step:

| Step | What should be read out |
| --- | --- |
| 1. Open an order that's open. Go to *Quantity* of the first line with Tab | The name of the box, that it's required, and its value |
| 2. Type 0. Press *Add order line*, type 5 as its price, and leave its product empty | In the new line, first *Product*, as a box with choices |
| 3. Press *Save* | "Nothing was saved yet. Please correct:", and the first link, "Order lines 1: Quantity" |
| 4. Press Enter on that link | *Quantity*, that it's invalid, and "Ensure this value is greater than or equal to 1" |
| 5. Type 7. Go on to the empty product | *Product*, that it's invalid, and "This field is required" |
| 6. Type "tro" and wait. Press the down arrow | That there are choices, then "Smoked trout" and that it's selected |
| 7. Press Escape, then *Remove* in that line | "Removed", and the button *Add order line*, which has the focus |
| 8. Press the link *Add another customer* | A dialog, its name "Add customer", and the box *Company* |
| 9. Press Tab until it starts again | Nothing of the page behind it |
| 10. Press Escape | The link *Add another customer*, which has the focus again |
| 11. Press *Save* | The list, and that the order was changed |

### With an input method

Tests put letters into a box at once. Someone who writes Chinese, Japanese or Korean, or accents with a dead key, builds
them up from several keys. Before a release that changes boxes, try this with a real input method, in one browser on
each system:

| Step | What should happen |
| --- | --- |
| 1. Open an order, start a word in *Customer*, and choose from the input method's own list with Enter | The word stays in the box, and no customer is chosen yet |
| 2. Do the same in the *Company* of a customer | The form isn't sent |
| 3. Save, and open the customer again | The name as you wrote it |

## Round trips

Saving a form that nobody touched has to leave the database as it was, and a change to one box has to change one
value. `tests/round_trips.py` checks that. It opens a form, sends back what a browser would, and compares every row of
every table before and after. Then it does the same in Django's admin, which has to leave the same behind:

```python
class ProductTests(RoundTripMixin, TestCase):
    def test_product(self):
        self.client.force_login(self.user)
        self.assert_untouched(self.product)
        self.assert_saves(self.product, {"price": "3.50"}, {"price": Decimal("3.50")})
```

`tests_roundtrips` has a model for each kind of field, relation and inline. The examples and the packages have a
`test_round_trips.py` too. A new widget, or a script that changes what's sent, needs a test there. If saving is meant to
change something, such as a time stamp, name it in `touched_by_saving` or `ignored_tables`.

Some values don't fit in a form, so saving changes them in Django's admin and in Backroom alike:

| Stored | After saving |
| --- | --- |
| Blanks around a text | Without them |
| `""` in a text field with `null=True` | `None` |
| Parts of a second in a time | Whole seconds |
| A time in the hour that comes twice when summer time ends | The form asks for another one |
| `None` in an `ArrayField` or `HStoreField` | An empty one |
| A range without an end on either side, or an empty one | `None` |
| A range of decimals that includes its upper end | One that doesn't |

The other way round, Django's admin gives every line break in a text the same kind, and Backroom keeps them as they
are as long as nobody changes the text. After a change to a text with several kinds, it has one kind in Backroom too.

### Made-up values

`tests_properties` saves numbers, text with several kinds of line breaks, and dates that
[Hypothesis](https://hypothesis.readthedocs.io) makes up, in English, German and Dutch. The numbers go through each kind
of box, with and without thousands separators. A run tries 20 values for each test, the same ones every time. Before
you change how a value is shown or read, try more of them, which are new in each run:

```console
$ PROPERTY_EXAMPLES=150 tox -e properties
```

A failure ends with the simplest values that still fail. Add those to `tests_roundtrips` as a test of their own, so
that it runs without Hypothesis and on every version of Django. With `PGDATABASE` set, this uses PostgreSQL. To use
several processors, run
`.tox/properties/bin/python tests_roundtrips/manage.py test tests_properties --parallel`.

## Security scans

The workflow `security.yml` runs once a week and on pull requests. It looks for secrets in the
history, mistakes in the workflows, and known holes in Django, in what builds the stylesheet and
in the scripts in `static/backroom/vendor`. For those it reads the versions in the README beside
them, so change them there when you update one. On a public repository, GitHub's CodeQL reads the
code as well.

Actions in the workflows are named by commit, with the version in a comment. Dependabot suggests
newer ones once a month.

## What belongs in the code

Backroom should stay small enough for one person to look after. A problem gets fixed in the code if:

- someone could lose data,
- someone could see or change what they shouldn't, or
- many projects would run into it.

For anything else, say in the guides how to get around it.

`compat.py` has a few tricks that rely on how Django works inside, such as reading a view's compiled
code. Don't add more of them, unless doing without would lose data or let someone in.

## Other packages

A third-party package gets code of its own only if many projects use it **and** it breaks
without. It must still be maintained, and we must have seen it in at least two real projects. Otherwise, write down in [](../guides/packages.md) how to make it work with the
ordinary options. Both kinds have a test in `tests_packages`, so that we notice when a new
release changes something.

## Scripts and styles

Only people who change Backroom itself need Node, never those who use it. Run `npm ci` once, then:

| Command | What it does |
| --- | --- |
| `npm run lint` | Looks for mistakes in the scripts and styles, and checks how they're formatted |
| `npm run fix` | Fixes what it can of that |
| `npm test` | The tests in `tests/scripts` |
| `npm run build` | Builds the stylesheet |

How a page behaves is tested in a real browser, in `tests/e2e`. `tests/scripts` has what that would
be slow for, or can't see:

- Functions that work something out, with many different inputs: dates in the order of several
  languages, slugs, shapes on a map, the axis of a chart.
- The names in templates. A misspelled `data-action`, `data-controller`, target or value does
  nothing in the browser, without an error. The test looks each of them up in the scripts.

djLint only looks for mistakes. Don't format the templates with it: that adds spaces that show on
the page.

### The stylesheet

The source is `styles/backroom.css`, written with [Tailwind](https://tailwindcss.com).
After changing it, or the classes in a template, run
`npm run build` and commit the result. CI fails if the built file is out of date.

## Translations

`src/backroom/locale` has a file for each language. It leaves out what Django translates
itself. To add a language, or after changing text in templates or code, install gettext,
then:

```console
$ cd src/backroom
$ python -m django makemessages --locale de --no-wrap --add-location file
$ python -m django compilemessages
```

Fill in the empty ones in `django.po` before the second command, and commit both files.
Skip strings that Django has; a test lists any that neither has.

Single words have the context `"backroom"`: `{% translate "Open" context "backroom" %}`.
Without it, our word for a link would replace a project's word for a status.

## Releases

1. In one commit, set `version` in `pyproject.toml`, name the same version in
   [](../guides/moving-over.md#install), and give "Not released yet" in the [changelog](changelog.md) the version
   and a date. A test compares the first two. The README names no version.
2. Look at what PyPI will show: run `python -m build`, and read the description in the wheel's `METADATA`. It's the
   README, with links and pictures that lead to the new tag on GitHub, so they only work once the tag exists.
3. Make a release on GitHub with a new tag, `v` and that version, such as `v0.1.0`.
4. The workflow `publish.yml` builds the package and runs all the tests. Then it waits: open the
   run under *Actions* and approve it. That puts the package on [PyPI](https://pypi.org).

A version on PyPI can't be replaced, only followed by a newer one.

## Documentation

These pages are Markdown, built with [Sphinx](https://www.sphinx-doc.org) and
[MyST](https://myst-parser.readthedocs.io). A change people will notice comes with its
documentation. To link to Django's:

```markdown
{attr}`~django.contrib.admin.ModelAdmin.list_filter`
```
