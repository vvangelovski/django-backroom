# What it has over Django's admin

Django's admin is good at what it's for: a page for each model, for people you trust, with
almost no code. Backroom keeps that, down to your `admin.py`, and adds what teams end up
building themselves once an admin is where they work all day.

**By itself** means that it's there once you've [installed it](guides/moving-over.md): an app
in the settings, one line in `urls.py` and `migrate`. For the rest,
the last column says what to write.

## Work isn't lost

| | Django's admin | Backroom | |
| --- | --- | --- | --- |
| Two people save the same object | The second silently undoes the first | What only the first one changed is kept. For the same field, [it asks](guides/forms.md#when-two-people-edit-the-same-object) | By itself |
| The login runs out while someone types | What they typed is gone | The page says so [and keeps it](guides/forms.md#a-save-that-cant-get-through) | By itself |
| The connection breaks | The browser's error page | The same: it's kept | By itself |
| Leaving a form with changes | Nothing is said | It asks first | By itself |
| [History](guides/forms.md#history) | "Changed Unit price." | "Unit price: 4.50 → 5.20" | [`HISTORY_VALUES`](reference/settings.md#history-values) |

![A message above the form says that someone changed the order lines](_static/screenshots/conflict.webp)

There are two limits. Two saves at almost the same instant can still overlap, because nothing is locked
between the check and the save. And if the connection breaks during a save, it may have gone through all the
same: look at the stored version before you save again, above all if you added rows.

## You see what others do

| | Django's admin | Backroom | |
| --- | --- | --- | --- |
| Someone else has the form open | You can't tell | ["Ana is editing this"](guides/live.md) | By itself. SQLite needs [a setting](guides/live.md#sqlite) and Django 5.1 |
| A list that's open | Stays as it was | Changed rows update, new ones are offered | By itself |
| An import or another long job | People wait for the page | [How far it is](guides/progress.md), on every page | A few lines in the job |

![A list of orders in which one just became Shipped, and a button that says: 1 new. Show](_static/screenshots/live-list.webp)

## Lists answer more

| | Django's admin | Backroom | |
| --- | --- | --- | --- |
| Finding a record | Open its model's list, then search | [Ctrl K](guides/search.md) from anywhere, in every model with `search_fields` | By itself |
| [Filters](guides/lists.md#filters) | Links in a column at the side | Dropdowns that show what they're set to | By itself |
| Filter by a range, a text or several choices | A filter class of your own, or a package | Ready to use | A name in `list_filter` |
| A status | Text | [A coloured label](guides/lists.md#coloured-labels) | `status_labels` |
| Rows inside other rows | A flat list, or a package's own script | [A tree](guides/lists.md#trees) to open and drag, with django-treebeard or django-mptt | By itself |
| Looking into a row | Open its page | [It opens in place](guides/lists.md#rows-that-open) | `row_details` |
| [A button on a row](guides/actions.md) | HTML and a view of your own | One method, with permissions and a question first if you like | `row_actions` |

![A list of orders with coloured labels. One order is open and shows its lines](_static/screenshots/list-details.webp)

![An area is dragged from one park into another, and Undo brings it back](_static/screenshots/tree-moving.webp)

## Forms fit the work

| | Django's admin | Backroom | |
| --- | --- | --- | --- |
| A long form | Sections that fold | Also [tabs](guides/forms.md#tabs-and-folded-sections), with the number of mistakes in each | A class on the section |
| Fields that only matter sometimes | Always there, or a script of your own | [They appear when needed](guides/forms.md#fields-that-appear-when-needed), and the server follows the same rule | `conditional_fields` |
| The order of inline rows | A number to type, or a package | [Drag them](guides/inlines.md#rows-that-can-be-dragged), also by finger or keyboard | `ordering_field` |
| Hundreds of inline rows | All on one page | [In pages](guides/inlines.md#many-rows) | `per_page` |
| A form with many inlines | Loads all of their rows each time | [Loads them when someone opens a tab](guides/inlines.md#rows-that-load-when-opened) | `lazy` |
| [Many photos](guides/pictures.md) | One box a file | Drop a whole folder, and drag them into order in a gallery | `gallery` |
| A photo that's too large or lies on its side | Another program | [Crop, turn and shrink it](guides/pictures.md#what-the-editor-offers) in the form | By itself |
| Formatted text | A package | [An editor](guides/forms.md#rich-text) | `rich_text_fields` |
| A button on a form | A template and a method | [One method](guides/actions.md) | `object_actions` |
| [Maps](guides/maps.md) | Editing only. People who may only look see coordinates | A map for them too, handles on the corners, boxes for latitude and longitude | By itself |

![Status is Refunded, so a box for the reason has appeared below it](_static/screenshots/conditional.webp)

![Three photos are dropped on a gallery, put in order, and one is cut to a banner](_static/screenshots/gallery-moving.webp)

## It's yours to shape

| | Django's admin | Backroom | |
| --- | --- | --- | --- |
| [The home page](guides/home-page.md) | A list of models | Figures, charts and tables that update themselves | One function |
| [Your colours and logo](guides/look.md) | Templates and a stylesheet | Three settings, for light and dark. More with [your own styles](guides/styling.md) | `ACCENT`, `SIDEBAR_COLOR`, `LOGO` |
| [The menu](guides/look.md#sidebar) | All apps and models, by name | Your groups, order, links and icons | `SIDEBAR` |
| Telling staging from production | A template | [A label on every page](guides/deploying.md#telling-staging-from-production) | `ENVIRONMENT` |
| [Your own additions to a page](guides/templates.md) | Templates, for one app or model or all | The same, with blocks that keep their names | A template |

![A home page as a control room. A cold room gets too warm, and its tile turns red](_static/screenshots/coldchain-moving.webp)

[Try it yourself](examples/index.md): the example shop has both admins side by side, and six more
projects show the rest.

## Help with the move, and after it

- **[Skills for your coding agent](guides/coding-agents.md)** are in the package, with the
  documentation for your version: for starting a project, moving over, building, branding, upgrading and
  troubleshooting. Your agent doesn't have to guess.
- **[A script that compares both admins](guides/coding-agents.md#check-that-nothing-was-lost)** opens
  the pages of every model in each, with different permissions, and lists what's different.
- **[Checks](reference/checks.md)** name each of your templates and methods that doesn't carry
  over, when you run `manage.py check`.

## What stays the same

Permissions, `get_queryset()`, `save_model()`, bulk actions, form classes and the change log
are the ones you have. Backroom [calls the same methods in the same
order](project/how-it-works.md). And you can go back: the options above are plain attributes
that Django's admin ignores.

## When Django's admin is the better choice

- **It does all you need.** If a few people you trust use it now and then, it's one package less.
- **You need something proven.** Backroom is a beta, and nobody uses it in production yet.
- **You rely on a package with admin pages of its own** that isn't on [our
  list](guides/packages.md). Its pages may stay in Django's look.
- **You need another language.** Our own texts are in English, German, Spanish, French, Dutch
  and Hebrew. In others, what comes from Django is translated and the rest is English.

[Moving over](guides/moving-over.md) says what else is different, and how to run both side by
side while you compare.
