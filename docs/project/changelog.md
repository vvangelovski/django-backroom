# Changelog

## 0.1.0b3

2026-12-24. Some names have changed, so that they can stay the same from 0.1.0 on. If you used
0.1.0b2, search your project for the names on the left.

These still work, with a warning, and stop working in 0.1.0:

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

Fixed:

- **Saving a form unchanged could store something.** If an inline had a PostgreSQL `ArrayField` with
  a default such as `list` and an empty row at the end, each save added a row. The history said
  that such a field had changed.
- **A form with a field called `matches` couldn't be saved,** and with one called `method`,
  `dataset`, `target` or `elements`, some of the protection against losing your work was off.
- If the search failed for one model, for example because its database was down, the search box
  found nothing at all.
- With middleware that uses `request.session` after the view, live updates were a server error.
- A slug lost Greek letters with an accent.
- A field that depends on a group of choices stayed hidden if the group had only one.
- On a map, a `MULTIPOINT` with brackets around each point was misread if the first number was 0.

## 0.1.0b2

2026-12-24. The first version on PyPI.
