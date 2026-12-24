# Turbo and Stimulus

Both are on every page of the admin. Install nothing. Most of this is a view and a small template.

## 1. See if it's there already

`row_details` (rows that open), `object_actions` with `confirm`, tabs, `lazy` inlines, live lists and
`backroom.progress` need no code of yours: `jobs/recipes.md`.

## 2. Pick the pattern

Open `docs/guides/turbo.md` at that heading and build on what's there. `...` in it stands for lines that
are left out: the whole files are in
[`example/desk`](https://github.com/vvangelovski/django-backroom/tree/main/example/desk) in the
repository.

| Wanted | Heading | Made of |
| --- | --- | --- |
| Slow information, such as from another service | Show slow information later | Frame with `src` in a `readonly_fields` method |
| Details of what was just picked | Show details of what was picked | Frame, and the `follow` controller |
| Notes or comments under a form | Notes under a form | Frame with a form, in the `below` block |
| One value to change in the list | Change one value in a list | Frame in a cell |
| A window over the list | A quick look | Link with `data-turbo-frame`, `<dialog>` |
| A result that follows what's typed | A preview while typing | `GET` form into a frame, `autosend` |
| One press, several places | One button, several updates | `<turbo-stream>` answer |
| Cards to drag between columns | A board | A small form on each card, `board` |
| Tabs that load when opened | Tabs that load when opened | Links in a frame |
| A total, a counter, a copy button | Small helpers | A controller, no server |

## 3. Build it, in this order

1. **The view,** with its address from `get_urls()`, wrapped in `self.admin_site.admin_view`:

   ```python
   def get_urls(self):
       notes = self.admin_site.admin_view(self.notes_view)
       return [
           path("<int:pk>/notes/", notes, name="shop_order_notes"),
           *super().get_urls(),
       ]
   ```

2. **Its permission check.** Anyone on the staff can type the address:

   ```python
   def notes_view(self, request, pk):
       order = get_object_or_404(self.get_queryset(request), pk=pk)
       if not self.has_view_permission(request, order):
           raise PermissionDenied
   ```

   A view that changes something asks `has_change_permission()`, and only acts on `POST`.

3. **The piece it answers with,** drawn with `render()`: `<turbo-frame id="notes">…</turbo-frame>`.
   The `id` is the same as on the page. In a list, put the object's key in it.
4. **The frame on the page,** from a method in `readonly_fields` with `format_html()`, or from a block
   in `backroom/<app>/<model>/form.html`.
5. **The script, if any,** from the `head` block after `{{ block.super }}`, with `defer`:

   ```js
   Backroom.application.register(
     "shop-total",
     class extends Stimulus.Controller {
       connect() {}
     },
   );
   ```

   Don't start its name with `br-`: those are ours.

## Rules that catch people

- **A mistake answers 422, success redirects** or answers with a stream. With 200 after a `POST`,
  nothing seems to happen.
- **No form inside a form.** A frame among the fields can hold links, not a form. Use `below`.
- **A stream** needs `content_type="text/vnd.turbo-stream.html"`.
- **A link that leaves the frame** needs `data-turbo-frame="_top"`.
- **A download** needs `data-turbo="false"`.
- **A whole page of your own** extends `backroom/base.html` and is a `TemplateResponse`. With
  `render()`, its menu is empty. Only pieces use `render()`.
- **`DOMContentLoaded` runs once.** Pages change without a full load, so use a controller, or
  listeners on `document`. For a new inline row there's `formset:added`.
- In links and redirects, `reverse(..., current_app=request.current_app)`, or
  `self.admin_site.name`, so that they work at a second address too.

## Check

Add a test for each view: someone without the permission gets 403, a mistake 422. Then in a browser:
go to another page and back, and see that it works without loading the page anew. If it doesn't, the
end of `docs/guides/turbo.md` has a table of symptoms.
