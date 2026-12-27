# The list of pages

```console
$ python manage.py backroom_audit
$ python manage.py backroom_audit --format json
```

This lists five pages for each registered model, and says for each whether Backroom or Django's admin draws it, and
why. [How to use it when you move over](../guides/moving-over.md#list-every-page).

It doesn't run the [system checks](checks.md), so run `python manage.py check` as well.

It goes by what's registered on each site, as those checks do, and not by the addresses in
`urls.py`. So it says what `site_urls()` makes of a site, also of one that you haven't given to it yet.

**It doesn't prove that a page works.** It can't see a script that no longer runs, or a page that fails.

## What it lists

| Page | In JSON | |
| --- | --- | --- |
| List | `list` | |
| Form | `form` | To add and to change an object |
| Form in a pop-up | `form_popup` | The box that opens from another form. It can be Backroom's when the form isn't |
| Delete page | `delete` | |
| History | `history` | |

It leaves out:

- the list in a pop-up, which is always Backroom's,
- pages of a site, such as the home page and the one to log in. [Check W004](checks.md) names those that are Django's,
- pages that you or a package add in `get_urls()`,
- the page that asks before several rows are deleted.

## The groups

Look at these
: Django's page, because of a template or method that Backroom's can't show. Or Backroom's page, which leaves one out
  that nobody may have looked at: in a pop-up, or because `django_pages` is inherited from a base class. Check W004
  warns about most of these, but not about the pop-ups, nor about a template for one app or model that an inherited
  `django_pages` hides.

Up to the project's own code
: A view such as `changelist_view()` is yours or a package's, or `get_urls()` puts another one at that address. It
  usually ends in the page that's named, but can answer with anything, so the list can't know.

Django's by choice, or without an address
: `django_pages` asks for Django's page, or `get_urls()` leaves the address out.

Backroom's, with nothing to do
: The rest.

Templates for the whole admin, such as `admin/base_site.html`, are named once at the top, as in check W003. They leave no
page to Django.

## JSON

It has every page, in an order that stays the same, so you can keep it and compare it with a later one.

| Key | |
| --- | --- |
| `version` | `1`. It goes up when a key is renamed, removed or means something else. New keys can appear without that |
| `scope` | `"registrations"`: it goes by what's registered, not by addresses |
| `complete` | `false` if something failed |
| `summary` | Counts of `sites`, `models` and `pages`, of each `renderer`, and of those to `review` and those that are `uncertain`. A model on two sites counts twice |
| `errors` | What failed: `site`, `app`, `model`, `page` and the class of the `error`. All but the last are `null` if the addresses didn't load |
| `site_wide_templates` | What check W003 names |
| `pages` | See below |

Each of the `pages` has:

| Key | |
| --- | --- |
| `site`, `site_class`, `app`, `model`, `admin`, `page` | Which page it is. `admin` is the `ModelAdmin` class |
| `renderer` | `"backroom"`, `"django"`, or `"none"` if it has no address |
| `decision` | `"explicit"` if `django_pages` is on the class itself, `"inherited"` if it's from a base class, `"automatic"` if the page is left to Django because of a template or method, and `"default"` for the rest |
| `decided_by` | The class that has `django_pages`, or `null` |
| `customizations` | What only Django's page can show: `name`, and the class it's `defined_in`, which is `null` for a template |
| `certain` | `false` if the project's own code answers first |
| `review` | `true` for those under "Look at these" |
| `reason`, `next_step` | For people. The words can change at any time |

## When it fails

It ends with 0 if the list is complete, also if pages are Django's. It ends with 1 if something failed, such as your
`urls.py` or a `get_urls()`. The list then has the rest, and the error is on stderr. `--traceback` shows where it
came from.

## What it runs

It opens no page, reads no objects and changes nothing. But like every command, it starts your project: your settings,
`admin.py` and `urls.py` are loaded, and each `get_urls()` is called. What they print goes to stderr, except what your
settings or apps print while Django starts. That would come before the JSON.
