# Python API

What you can import. Anything else may change without notice.

`backroom.site_urls(site, name=None)`
: [Serves a site with Backroom's pages.](adminsite.md)

`backroom.actions.action(*, description=None, permissions=None, confirm=None, danger=False)`
: [Decorates a method](../guides/actions.md) for `row_actions` or `detail_actions`.

`backroom.dashboard`
: [`Number`, `Chart` and `Table`](../guides/home-page.md#parts), for the home page.

`backroom.filters`
: [`AutocompleteFilter`, `DateRangeFilter`, `MultipleChoiceFilter`, `NumberRangeFilter`, `TextFilter` and
  `FormFilter`](../guides/lists.md#filters), for `list_filter`.

`backroom.hints.changed(what)`
: [Tells open pages](../guides/instant-updates.md#what-sends-the-news) that an object changed, or any of a
  model. Only needed after `update()` and the like.

`backroom.progress.start(request, label, total=None)`, `backroom.progress.resume(key)`
: [Shows how far something is](../guides/progress.md) that takes longer than a request.

`backroom.widgets`
: [The form widgets.](widgets.md)

In the browser, `window.Backroom.application` is the
[Stimulus application](../guides/templates-and-scripts.md#scripts).
