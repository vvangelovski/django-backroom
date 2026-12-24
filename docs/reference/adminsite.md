# `AdminSite` and URLs

## `site_urls(site, name=None)`

Serves an {class}`~django.contrib.admin.AdminSite`'s registrations with Backroom's pages.

```python
from backroom import site_urls

path("admin/", site_urls(admin.site))
```

`site`
: Any `AdminSite`: Django's own, one you made, or the one you set as the
  [default](inv:django:std:label#overriding-default-admin-site).

`name`
: The name that tells this admin's URLs apart from another's. Only needed when the same
  site is served twice.

Call it in `urls.py`, where the registrations are complete. Backroom works on a copy, so
Django's admin can serve the same site elsewhere. What you set on the site afterwards, such as
`site_header` or `has_permission`, counts too.

## Options of the site

| Option or method | |
| --- | --- |
| `site_header`, `site_title`, `index_title`, `site_url`, `empty_value_display` | Work |
| `login_form`, `password_change_form`, `final_catch_all_view` | Work |
| `has_permission()`, `each_context()`, `get_app_list()`, `admin_view()`, `get_urls()` | Work |
| `index()`, `app_index()`, `login()`, `logout()`, `password_change()`, `autocomplete_view()` | Can be overridden. `super()` leads to Backroom's page |
| `enable_nav_sidebar` | No effect |
| `index_template`, `app_index_template`, `login_template`, `password_change_template` | That page is [left to Django](../guides/moving-over.md#pages-with-templates-of-your-own) |
| `logout_template`, `password_change_done_template` | No effect |

`index(request, extra_context={"title": "…"})` changes the heading of the home page, as in
Django.

What an overridden `each_context()` adds is available in every template.

## Names of URLs

The names are [Django's](inv:django:std:label#admin-reverse-urls), so existing links keep
working:

```python
reverse("admin:shop_order_change", args=[order.pk])
```

When the same site is served twice, say which one you mean:

```python
reverse("admin:index", current_app="new_admin")
```

Inside an admin page it's in `request.current_app`, and
the `{% url %}` tag uses it by itself.

Backroom's own pages have names that start with `backroom_`, and each model has
`<app>_<model>_action` and `<app>_<model>_row_details` as well. Keep them free for it.
