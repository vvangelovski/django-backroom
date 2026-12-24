# Speed on big tables

How long pages take with a million products, a million orders and three million order
lines, next to Django's admin on the same database:

| Page | Django | Queries | Backroom | Queries |
| --- | --: | --: | --: | --: |
| Products, first page | 318 ms | 6 | 308 ms | 6 |
| Products, last page | 1,014 ms | 6 | 1,017 ms | 6 |
| Products, search | 308 ms | 6 | 344 ms | 6 |
| Products, search without a match | 312 ms | 6 | 322 ms | 6 |
| Products, by status | 185 ms | 6 | 195 ms | 6 |
| Products, sorted by price | 321 ms | 6 | 357 ms | 6 |
| Orders with their totals, first page | 7,166 ms | 8 | 6,947 ms | 8 |
| Orders, one month | 819 ms | 7 | 851 ms | 7 |
| Orders, search | 2,580 ms | 8 | 2,479 ms | 8 |
| Customers (200,000), first page | 77 ms | 5 | 74 ms | 5 |
| An order | 36 ms | 12 | 29 ms | 14 |
| A product | 21 ms | 7 | 22 ms | 10 |
| Look-up | 276 ms | 4 | 147 ms | 3 |
| Look-up, before typing | 177 ms | 4 | 120 ms | 3 |
| Search box | | | 628 ms | 8 |

Lists take about as long as in Django's admin, because both run the same queries, and the
database does nearly all of the work. Differences of a tenth are chance. Look-ups with
many matches are faster, because they don't count them. With few, they can be slower: with 200,000
users and an e-mail address typed in full, 175 ms instead of 85. The search box looks through four tables
one after the other. Django's admin has none.

The shop has no indexes for any of this, on purpose. With one on the name, the first page
of products takes 67 ms in both.

These are medians of five requests in one process, without a web server or the time a
browser needs. Django 6.1.4, PostgreSQL 16, four processor cores.

## If your lists are slow

It's nearly always one of these:

- **Sorting without an index.** Django's admin, and so Backroom, sorts by your `ordering`
  and then by the primary key. An index on both makes the first page quick:
  `models.Index(fields=["name", "-id"])`.
- **Totals in `get_queryset()`.** The orders above add up their lines, which the database
  does for every order before it can sort and count. Store the total, or work it out for
  the rows on the page.
- **`date_hierarchy`** reads all the dates. Leave it out, or use a
  [`DateRangeFilter`](../guides/lists.md#filters).
- **A dropdown filter with thousands of choices.** Use an
  [`AutocompleteFilter`](../guides/lists.md#filters).
- **Counting everything.** Set
  {attr}`~django.contrib.admin.ModelAdmin.show_full_result_count` to `False`.
- **Searching inside text.** "Contains" can't use a normal index. On PostgreSQL, a trigram
  index helps. So does `search_fields = ["=number"]` for what people type in full.
- **Look-ups with a paginator of your own.** If the related `ModelAdmin` has its own
  `paginator` or `get_paginator()`, look-ups use it, and count if it counts.
- **The search box.** [Choose the tables](../guides/search.md) it covers.

## Measuring again

`benchmarks/` fills a PostgreSQL database and prints the table above:

```console
$ createdb backroom_benchmark
$ export PYTHONPATH=benchmarks:example:src DJANGO_SETTINGS_MODULE=settings
$ python -m django migrate
$ psql backroom_benchmark -f benchmarks/fill.sql
$ python benchmarks/run.py
```
