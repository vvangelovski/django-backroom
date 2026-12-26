# Deploying

Backroom is a Django app with templates and static files. There's nothing to build,
and nothing else to run, unless you choose [instant updates](instant-updates.md).

1. Install it wherever your project runs, and keep the version fixed.
2. Run [`collectstatic`](inv:django:*:*#collectstatic) as you do for your other static files. If you use
   {class}`~django.contrib.staticfiles.storage.ManifestStaticFilesStorage` or
   WhiteNoise's version of it and skip this step, every page fails with "Missing
   staticfiles manifest entry". With `DEBUG` on they work, so you'd first see it on the
   server.
3. Run `python manage.py check --deploy`.
4. Run `python manage.py migrate`. There are two small tables, for
   [who has what open](live.md) and the [progress](progress.md) of long jobs.

## Upgrading

Deploying new static files while someone has a page open is safe. The next page they
open notices that Backroom's files have changed, and loads in full. That needs file names
that change with their content, as `ManifestStaticFilesStorage` and WhiteNoise's version
of it make. With plain names, browsers use the old files until their cache expires.

## Telling staging from production

Give each copy of the site that isn't production a label, so that nobody edits the wrong one:

```python
BACKROOM = {"ENVIRONMENT": os.environ.get("ENVIRONMENT_LABEL")}
```

With `ENVIRONMENT_LABEL=Staging`, every page has a label beside the site's name, a line along
the top, and "Staging:" in the title of its browser tab. The login page has it too. Without
the variable, nothing changes. See [`ENVIRONMENT`](../reference/settings.md#environment) for
other colours.

![The sidebar with a label that says Staging](../_static/screenshots/environment.webp)

## Content security policy

A [content security policy](inv:django:std:doc#ref/csp) is a header that tells browsers
what a page may load. If you don't send one, skip this part.

Pages work under a strict policy, without `unsafe-inline` or `unsafe-eval`. They need:

| Directive | Needs | For |
| --- | --- | --- |
| `script-src`, `style-src`, `font-src`, `connect-src` | Where your static files are, and `'self'` | Everything. The palette is served from your own site at `theme.css` |
| `img-src` | The same, and `data:` | Icons |
| `img-src` | Your tile server | [Maps](maps.md) only |
| `frame-src`, `frame-ancestors` | `'self'` | Pop-ups for adding a related object. Without it they stay blank, and no check says so |

If you have a policy already, add what's missing to its lines. A line such as `style-src`
replaces `default-src`, so it has to name every address it needs. The pop-ups also work with
Django's {setting}`X_FRAME_OPTIONS` set to `DENY`.

For example, with Django 6.0's {setting}`SECURE_CSP`:

```python
from django.utils.csp import CSP

MIDDLEWARE = [
    ...,
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

SECURE_CSP = {
    "default-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:", "https://tile.openstreetmap.org"],
    "frame-ancestors": [CSP.SELF],
}
```

The browser's console still lists a few blocked styles. Turbo and Trix add them with a
script, and Backroom's stylesheet has the same rules, so nothing is lost. To allow them
as well, add {func}`~django.template.context_processors.csp` to your context processors
and `CSP.NONCE` to `style-src`.

Your own scripts, and anything third-party packages add, may need more.

## Uploaded files

An uploaded HTML or SVG file can hold a script. If someone opens it at the admin's own
address, the script runs with their login. That's so with Django's admin too, and
[Django's advice](inv:django:std:label#user-uploaded-content-security) is to serve uploads
from another domain.

Backroom lets the browser load uploaded files by itself, and never as part of a page of
its own. It recognises its pages by an `X-Backroom` header, so if your proxy removes
headers it doesn't know, let that one through. Without it every link loads in full.

If your static files are on another host, its answers for the fonts need the header
`Access-Control-Allow-Origin`. Browsers refuse them otherwise, and show a font of the computer's.

## With Jinja2

If another engine comes before Django's in `TEMPLATES`, it must leave out Backroom's templates, as it
probably does with those in `admin/`. Otherwise every page fails, such as with "Encountered unknown
tag 'load'", and [check E010](../reference/checks.md#errors) says so. With django-jinja, for example:

```python
"OPTIONS": {"match_regex": r"^(?!(admin|backroom|registration)/).*\.html$"}
```

If you can, put Django's engine first instead.

## Behind a proxy

If the proxy only lets some addresses through, allow everything below the admin's
address. Besides the pages you know, there are `search/`, `autocomplete/`, `session/`,
`logged-in/`, `live/`, `theme.css` and `jsi18n/`.

[Instant updates](instant-updates.md) need a rule of their own, for `live/stream/`.

[Rules for one address](moving-over.md#try-it-beside-djangos-admin) don't protect
another. Check this if you serve two admins.
