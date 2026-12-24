# Changelog

## Not released yet

Some names have changed, so that they can stay the same from 0.1.0 on. If you use 0.1.0b2, search
your project for the names on the left.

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

Fixed:

- A slug lost Greek letters with an accent.
- A field that depends on a group of choices stayed hidden if the group had only one.
- On a map, a `MULTIPOINT` with brackets around each point was misread if the first number was 0.

## 0.1.0b2

2026-12-24. The first version on PyPI.
