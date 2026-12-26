# Move a project over

**Is it a small one?** That's a project without `templates/admin/`, `*_template =`, `class Media` or
overridden admin views, without a content security policy, another template engine than Django's or
huge tables. Then do "Install" and "Switch" below, look for secrets, and go to
`jobs/check.md`. It's three lines of code.

Otherwise read `docs/guides/moving-over.md` too: up to "Pages with templates of your own", and of the
rest what you find in part 1.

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
- [ ] `list_filter` classes with a `template` of their own. `check` names them as I001 later
- [ ] `admin.site.urls` in every file, not only `urls.py`: a plugin registry that sets it again
      would bring Django's admin back. Also `include()` of a package that brings the admin's addresses, and
      log-in routes or middleware that go by the admin's path
- [ ] a content security policy, `X_FRAME_OPTIONS` and hashed static files: read
      `docs/guides/deploying.md` if there are any
- [ ] third-party packages with an admin of their own: `jobs/packages.md`
- [ ] tables with more than 100,000 rows. Set `SEARCH` before anyone logs in
- [ ] actions that work with nothing ticked. They need a link: `jobs/troubleshoot.md`
- [ ] the language staff use. Backroom's own texts are in English, German, Spanish, French,
      Dutch and Hebrew

Run the project's tests and keep the result.

## 2. Install

1. Add `django-backroom` where the project lists its requirements, with its exact version.
2. Add `"backroom"` to the end of `INSTALLED_APPS`. Keep `"django.contrib.admin"`.
3. Run `manage.py migrate`, then `manage.py check`. Each `backroom.` warning is something to
   decide on.

## 3. Switch

Change the line in `urls.py` to `path("admin/", site_urls(admin.site))`. Don't rewrite
`admin.py` for this.

**If staff use the admin a lot, recommend a second address first,** in staging or production:
`path("new-admin/", site_urls(admin.site, name="new_admin"))`, beside `admin.site.urls`. They do their
real work there before you switch. Ask, if the user hasn't said. Check that whatever protects the first
address also protects the second.

**Run the project's tests now,** before you move any page. For tests that fail, see
`jobs/troubleshoot.md`. If there's a second step to logging in, try it with a password only.

## 4. Replace what doesn't carry over

A page that W004 names still works, in Django's look. Start with these and with the project's
own templates in W003, before you change any fields:

1. Find what the template adds. Often it's one link, button or warning.
2. Replace it: `jobs/templates.md` has a table from Django's blocks to ours.
3. If a template of ours took its place, you're done. If something else did, such as a
   button, set `django_pages = []` on that class.

**Never set `django_pages = []` just to silence the check.** Buttons or totals would disappear.

Templates in W003 have no such switch. Once you've replaced what they add, the warning stays until
they're deleted, or `backroom.W003` is in `SILENCED_SYSTEM_CHECKS`.

## 5. Check, then report

Follow `jobs/check.md`. Then say what changed, what's left to Django, what you didn't test,
and what could be deleted.

Ask before you remove the project's old templates, and before you add Backroom's extras. Moving
needs neither. If you can't ask, leave both. `secret_fields`, `unrecorded_fields` and `SEARCH`
aren't extras: they belong to the move.
