# Move a project over

**Is it a small one?** That's a project without `templates/admin/`, `*_template =`, `class Media` or
overridden admin views, without a content security policy, another template engine than Django's or
huge tables. Then install it, switch, look for secrets, and go to `jobs/check.md`. It's three lines of code.

**The steps are in `docs/guides/moving-over.md`,** and only there. This file says what to look for first, in
which order, and what to ask. For a small project, read the guide's "Install" and "Switch". Otherwise read it up to
"Pages with templates of your own", and of the rest what you find in part 1.

**On django-unfold?** `docs/guides/from-unfold.md` first. Its tables say what each option becomes.

## 1. Take stock, before you change anything

Search the project for:

- [ ] `templates/admin/`, and `*_template =` on admin classes. **Read the ones directly in
      `templates/admin/`:** they're dropped without a fallback, with any warning or button in them
- [ ] secrets, such as API tokens: models named by one, and fields without a telling name.
      Look for JSON fields, encrypted fields, and form fields that the model doesn't have:
      `grep -rnE "JSONField|Encrypted|PasswordInput|encrypt\(" --include='*.py' .`
      Put them in `secret_fields`. **Leave `HISTORY_VALUES` off** unless the user asks for old and new
      values in the history. Then personal data that the project deletes later belongs in `unrecorded_fields`
- [ ] what adds a second step to logging in
- [ ] `get_urls`, `changelist_view`, `change_view` and `each_context` overrides
- [ ] `django.jQuery`, `class Media` (more than a few lines: `docs/guides/jquery.md`), and CSS that names Django admin's HTML. **See whether each
      script works today,** in a browser: if it never did, a new one changes what staff see. One
      that shows and hides fields can often become `conditional_fields`
- [ ] `list_filter` classes with a `template` of their own. `check` names them as I001 later.
      One with a box for text can become a `TextFilter`: `docs/guides/lists.md`
- [ ] `admin.site.urls` in every file, not only `urls.py`: a plugin registry that sets it again
      would bring Django's admin back. Also `include()` of a package that brings the admin's addresses, and
      log-in routes or middleware that go by the admin's path
- [ ] a content security policy, `X_FRAME_OPTIONS` and hashed static files: read
      `docs/guides/deploying.md` if there are any. A policy needs `'self'` in `frame-src` and
      `frame-ancestors`, or pop-ups stay blank
- [ ] third-party packages with an admin of their own, and django-debug-toolbar: `jobs/packages.md`
- [ ] middleware that acts on every `POST`, or logs people in: "Middleware" in the guide
- [ ] tables with more than 100,000 rows. Set `SEARCH` before anyone logs in
- [ ] actions that work with nothing ticked. They need a link: `jobs/troubleshoot.md`
- [ ] the language staff use: see "What people will notice" in the guide

Run the project's tests and keep the result.

## 2. Install

The guide's "Install". Put `"backroom"` at the end of `INSTALLED_APPS`. Each `backroom.` warning of
`manage.py check` is something to decide on.

## 3. Switch

The guide's "Switch". Don't rewrite `admin.py` for this.

**If staff use the admin a lot, recommend a second address first,** in staging or production, as in
"Try it beside Django's admin". Ask, if the user hasn't said. Check that whatever protects the first
address also protects the second.

**Run the project's tests now,** before you move any page. For tests that fail, see
`jobs/troubleshoot.md`. If there's a second step to logging in, try it with a password only.

## 4. Replace what doesn't carry over

The guide's "Pages with templates of your own" explains W004. Start with those pages and with the
project's own templates in W003, before you change any fields:

1. Find what the template adds. Often it's one link, button or warning.
2. Replace it: `jobs/templates.md` has a table from Django's blocks to ours.
3. If something else than a template took its place, set `django_pages = []` on that class.
   **Never do that just to silence the check.** Buttons or totals would disappear.

Templates in W003 have no such switch. Once you've replaced what they add, the warning stays until
they're deleted, or `backroom.W003` is in `SILENCED_SYSTEM_CHECKS`.

## 5. Check, then report

Follow `jobs/check.md`. Then say what changed, what's left to Django, what you didn't test,
and what could be deleted.

Ask before you remove the project's old templates, and before you add Backroom's extras. Moving
needs neither. If you can't ask, leave both. `secret_fields`, `unrecorded_fields` and `SEARCH`
aren't extras: they belong to the move.
