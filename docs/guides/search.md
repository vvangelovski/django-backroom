# Search box

A customer calls about an order. In Django's admin you find the right model in the menu, open
its list and search there. Here you press Ctrl K, type the customer's name and press Enter.

Ctrl K, or ⌘ K on a Mac, opens a box that finds pages and records from anywhere. So
does the search button in the sidebar. There's nothing to set up.

![The search box over a list, with two products found](../_static/screenshots/search.webp)

It looks through the names in the sidebar, and through every model whose `ModelAdmin`
has {attr}`~django.contrib.admin.ModelAdmin.search_fields`. Each model uses its own
`get_queryset()` and `get_search_results()`, and people only find what they may view.
It shows the first five records of each kind, and a link to the list with the rest.
Enter opens the first result, unless another one was picked with the arrow keys.

A record whose name contains [a secret](access.md#secrets), such as an API token, isn't
shown. If a secret field of yours has an ordinary name, list it in `secret_fields`.

If some of your tables are large, name the ones to cover:

```python
BACKROOM = {"SEARCH": ["shop.Product", "shop.Order"]}
```

An empty list leaves only pages.

Without that setting, a model that took more than 0.7 seconds is left out for the next half
hour, and gets a link to its own list instead. A search stops after a second and a half in the
same way. That's a safety net: someone waited for it to notice.

If a model's search fails, the box says so and links to its list, and the others are still searched. That can be
the bare name of a foreign key in its `search_fields`, a database that's down or an error in your own code. The
reason is in the log named `backroom`.

## Making records easy to find

- For a number people type in full, use an exact lookup: `search_fields = ["=pk"]`.
- People also type what they see, such as "Order 41". If nothing has that text in it,
  Backroom drops the model's name and looks for "41". This works in lists and lookups
  as well.
- To accept other spellings, such as an invoice number with a prefix, clean the term
  first:

  ```python
  def get_search_results(self, request, queryset, term):
      term = term.strip().removeprefix("INV-")
      return super().get_search_results(request, queryset, term)
  ```

- What was typed is in `term`. Don't read it from the address with `request.GET["q"]`: that's only its name in the
  list, and the box and look-ups call it `term`, as Django's look-ups do.
- Lookups that start with `^` or `=` can use a database index. The default, "contains",
  can't.
- SQLite only ignores capitals in English letters, so "пешо" doesn't find "Пешо".
  PostgreSQL and MySQL do. Use one of those if your data has other letters.
