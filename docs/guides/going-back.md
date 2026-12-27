# Going back to Django's admin

Backroom saves into your own tables, through your own `ModelAdmin` classes. It keeps nothing of your data anywhere
else. So going back is one line in `urls.py` and a restart, and **everything that people saved in the meantime is still
there**. You don't restore a backup and you don't touch a migration.

There are three separate steps. For most problems the first is enough:

| Step | What it does | When |
| --- | --- | --- |
| [1. Send people back](#send-people-back) | The address leads to Django's admin again. Backroom stays installed | At once, if something is wrong |
| [2. Remove the package](#remove-the-package) | Your code no longer needs Backroom | Later, if you don't want to try again |
| [3. Clean up the database](#clean-up-the-database) | Its two small tables go | Never, if you like. They do no harm |

## Before you switch

- [ ] **Keep what Django's admin needs:** `"django.contrib.admin"` in `INSTALLED_APPS`, your templates in
      `templates/admin/`, and options such as `change_form_template`. Delete them only when you're
      [sure you'll stay](moving-over.md#leaving-djangos-admin-for-good).
- [ ] **Make the switch a deployment of its own,** with nothing in it but the line in `urls.py`. Then you can take back
      that one change, and no other work goes with it.
- [ ] **Install and migrate before that,** in an earlier deployment, with Backroom at a
      [second address](moving-over.md#try-it-beside-djangos-admin).
- [ ] **Keep the list of pages:** `python manage.py backroom_audit --format json > before.json`.
- [ ] **Choose one object** that you may change, and note who will check it after the switch. Choose
      somebody with few permissions, too.
- [ ] **Agree on who decides** to go back, and on the reasons.
- [ ] **Go through these steps once** in staging, on a copy of the data. Time them.

Good reasons to go back:

- A save fails, or changes something that nobody touched.
- Someone sees or does more than they may, or can no longer do their work.
- A page or script that people need every day doesn't work, and there's no other way to do it.

If it's only one model's page, you don't have to go back. `django_pages = ["form"]` on that class
[gives it Django's page](moving-over.md#pages-with-templates-of-your-own), and the rest stays.

## Send people back

1. **Tell people** to save what they have open. If you can't wait, [this happens to open forms](#forms-that-are-open).
2. **Put the old line back:**

   ```python
   urlpatterns = [
       path("admin/", admin.site.urls),  # was: site_urls(admin.site)
   ]
   ```

   Is Backroom at a second address too? Take that line out, or leave it if people may go on trying. If you put a line
   above the `include()` of a framework, remove yours. Leave `"backroom"` in `INSTALLED_APPS`.
3. **Check:** `python manage.py check` and `python manage.py migrate --check`. Neither should say anything new.
4. **Static files:** Django's admin needs its own, and they've been collected all along, because
   `"django.contrib.admin"` is still installed. If each of your deployments collects them from nothing, run
   `python manage.py collectstatic` as usual.
5. **Restart every process that serves the site.** They read `urls.py` only when they start. As long as one of them still
   runs the old code, people get one admin or the other by chance.
6. If you cache pages or have rules for paths in a proxy, look at those for `/admin/` as well.

People stay logged in, and bookmarks work: the addresses are the same in both.

### See that it worked

Do this in a new private window, so that no page is left from before:

- [ ] Log in. The page has Django's look, with its styles.
- [ ] Open the object that was last saved in Backroom. Its values are there.
- [ ] Change something and save. Open it again: the change is there.
- [ ] Open its *History*. What was done in Backroom is in the list.
- [ ] Try one action or page of your own, and one file that was uploaded.
- [ ] Log in as the person with few permissions. They can do what they could before, and no more.
- [ ] Look in the server's log for errors.

### Forms that are open

Pages that people already have open come from the admin that's no longer there. Tell them: **reload the page before you go
on, but copy a long text first.** If they save without that:

| They have open | What happens when they save |
| --- | --- |
| A form or list of Backroom's, and `/admin/` is Django's again | It's saved, once. The message that says so is sometimes missing. **Look in the list before saving again,** or something new is there twice |
| A form of Django's, and `/admin/` is Backroom's now | It's saved, once |
| A form at the second address, such as `/new-admin/`, which is gone | Nothing is saved, and a notice says so. What they typed is still in the page: copy it before leaving |
| A form of Backroom's in which they press *Add* or *Look up* after you went back | Don't. The panel shows Django's page, and what's added or chosen there doesn't reach the form. The new object may exist all the same, so reload before trying again |

Backroom warns when someone else has [changed the same object](forms.md#when-two-people-edit-the-same-object).
Django's admin doesn't: the last one to save wins, as before.

## Remove the package

Do this when the address has been Django's for a while. In one deployment:

1. Take `"backroom"` out of `INSTALLED_APPS`, and `BACKROOM` out of the settings.
2. Search your project for `backroom`. An `import` of it stops your site from starting once the package is gone.
   Options that only Backroom reads, such as `object_actions` or `django_pages`, do nothing in Django's admin. What
   they did is missing there, so check that people don't need it.
3. Run `python manage.py check` and your own tests, in an environment without the package.
4. Take `django-backroom` out of your requirements. Deploy as usual, with `collectstatic` and a restart.
5. Go through [the same list](#see-that-it-worked) again.

## Clean up the database

You can leave this out. What stays behind has no ties to your own tables, and Django ignores it:

- the tables `backroom_presence` (who has what open) and `backroom_progress` (long jobs),
- two rows in `django_migrations` and two in `django_content_type`.

If you install Backroom again one day, they're used again.

To remove them, start **while the package is still installed** and nothing serves it any more:
`python manage.py migrate backroom zero` drops the two tables and nothing else. Once `"backroom"` is out of
`INSTALLED_APPS`, `python manage.py remove_stale_contenttypes --include-stale-apps` lists the content types that are left, and asks
before it deletes them (Django 3.1 or newer). Say yes only if `backroom` is all that it names.

Don't run `migrate backroom zero` to send people back. As long as Backroom answers at any address, it needs its tables.
