# Forms

A long form in Django's admin shows every field at once, and whoever saves last wins. Here it
can show what matters now, and it looks after what people typed:

- [Tabs](#tabs-and-folded-sections) split a long form, and say where the mistakes are.
- [Fields appear when they're needed](#fields-that-appear-when-needed), such as the reason for
  a refund.
- [Two people can edit the same object](#when-two-people-edit-the-same-object) without one
  undoing the other's work.
- [A save that can't get through](#a-save-that-cant-get-through) keeps what was typed, also
  after a login ran out.
- [The history](#history) can say what each value was before.

The last three need no setting. Forms follow {attr}`~django.contrib.admin.ModelAdmin.fields`,
{attr}`~django.contrib.admin.ModelAdmin.fieldsets`,
{attr}`~django.contrib.admin.ModelAdmin.readonly_fields` and your own form classes. The
extras below are plain attributes, which Django's admin ignores.

![An order's form, with buttons to refund and copy it above the fields](../_static/screenshots/form.webp)

## Tabs and folded sections

Put `"tab"` in a section's classes, and it becomes a tab:

```python
fieldsets = [
    (None, {"fields": ["name"]}),
    ("Selling", {"classes": ["tab"], "fields": ["unit_price"]}),
    ("Description", {"classes": ["tab"], "fields": ["description"]}),
    ("Record", {"classes": ["collapse"], "fields": ["created"]}),
]
```

![A product's form with a Description and a Selling tab](../_static/screenshots/form-tabs.webp)

Sections before the first tab stay above the tabs, and later ones without `"tab"` go below them.
`"collapse"` folds a section, as in Django. After a mistake,
each tab shows in red how many there are in it, and the first of those tabs opens. [Inlines](inlines.md) can be tabs too.

To link to a tab, end the address with the id of something in it: `…/12/change/#id_unit_price`, or
`#lines-group` for an inline.

## Fields that appear when needed

A reason only matters for a refund. With `conditional_fields`, it's out of the way until
then:

```python
conditional_fields = {
    "reason": {"status": ["refunded", "cancelled"]},
    "offer_ends": {"discontinued": False},
}
```

![Status is Refunded, so a box for the reason has appeared below it](../_static/screenshots/conditional.webp)

`reason` shows while `status` is one of the values listed. If the inner dictionary
names several fields, all of them have to match. Use the values the form sends: the
stored value of a choice, `True` or `False` for a checkbox, and the primary key for a
related object.

The rule also applies on the server. A field that's hidden when the form is saved
keeps its stored value, isn't required, and ignores anything sent for it. A new object
gets the model's default. If a required field has none, the form asks for it after all.

A hidden field isn't in the form while it's checked. If your form's `clean()` changes it, look first, or saving
fails:

```python
def clean(self):
    cleaned_data = super().clean()
    if "reason" in self.fields and cleaned_data.get("status") == "paid":
        cleaned_data["reason"] = ""
    return cleaned_data
```

:::{note}
Hiding a field isn't a way to protect it. To keep someone from seeing or changing a
value, use {meth}`~django.contrib.admin.ModelAdmin.get_readonly_fields` or
{meth}`~django.contrib.admin.ModelAdmin.get_fieldsets`.
:::

## Rich text

For texts that need a heading or a list, such as a product's description:

```python
rich_text_fields = ["description"]
```

![The editor, with buttons for bold, italic, links, headings and lists](../_static/screenshots/rich-text.webp)

This gives a {class}`~django.db.models.TextField` an editor with headings, lists,
quotes and links. It stores HTML. Pictures and other files can't be added.

A stored text can have more in it than the editor has buttons for. Headings of every level,
underlining, and raised or lowered text stay as they are when someone edits it. A table, a
video or a line across would be lost, so the form says so. Until someone changes the text, it's
kept as it is.

:::{danger}
**Clean the HTML before you show it on a page.** Someone can send HTML the editor would
never write, scripts included. [nh3](https://nh3.readthedocs.io) does this well:

```python
import nh3
from django.utils.safestring import mark_safe


@property
def description_html(self):
    return mark_safe(nh3.clean(self.description))
```
:::

## Choosing related objects

| Option | What people get |
| --- | --- |
| Nothing | A dropdown with every object. Fine for a few dozen |
| {attr}`~django.contrib.admin.ModelAdmin.autocomplete_fields` | A box that searches the server as they type |
| {attr}`~django.contrib.admin.ModelAdmin.filter_horizontal` or `filter_vertical` | Two lists, available and chosen, each with a search box |
| {attr}`~django.contrib.admin.ModelAdmin.raw_id_fields` | The ID, with a button that opens the list to pick from, and the object's name, which leads to its page |
| {attr}`~django.contrib.admin.ModelAdmin.radio_fields` | All choices at once |

![A search box for a customer offers two that match what was typed](../_static/screenshots/lookup.webp)

![Tags in two lists, available and chosen](../_static/screenshots/picker.webp)

If an object is linked to something that the field no longer offers, because of
{attr}`~django.db.models.ForeignKey.limit_choices_to` or a `formfield_for_foreignkey()` of yours, the field
shows it all the same, and saving asks for another. It's the same for a stored value that's no longer among a field's
`choices`. Django's admin would empty the field, or take the first choice, without saying so. Someone
who may not view the linked object sees its ID instead of its name.

Buttons beside the field add, edit or view the related object in a pop-up. They follow
the user's permissions, and appear for models registered with the same site.

A search box shows each object's `str()`. To say more there, without changing it everywhere,
use [`get_lookup_label()`](../reference/modeladmin.md#lookups) on the class of the model
that's looked up. To leave objects out of the box but not out of the list, look at the
address in its `get_search_results()`:

```python
class ExchangeAdmin(admin.ModelAdmin):
    search_fields = ["name"]

    def get_lookup_label(self, exchange):
        return f"{exchange.name} ({exchange.city})"

    def get_search_results(self, request, queryset, term):
        if request.resolver_match.url_name == "autocomplete":
            queryset = queryset.exclude(status="deleted")
        return super().get_search_results(request, queryset, term)
```

## Numbers and dates

Numbers can be typed with a comma or a point as the decimal separator. "1,250" could
mean two things, so it's refused with a message rather than guessed. So is "10.000" where
only whole numbers fit, which Django would store as 10. Scrolling over the box doesn't
change the number.

Dates use the browser's own picker, in the browser's own format. A date can be pasted as
`2026-12-24`, `24.12.2026` or with slashes in the order the browser uses. "26" becomes
2026, by Django's rule: 69 to 99 are the last century. If a date can't be read, the box
says so and stays as it was.

A number box refuses more than one cell pasted from a spreadsheet. A browser would run
them together, so that 10 and 120 became 10120.

*Today* and *Now* follow {setting}`TIME_ZONE`, as Django does. Someone whose computer is
in another zone sees its name beside the time.

## Files and pictures

Files can be dropped on their box or pasted into it, and pictures can be cropped and turned right
there. [Pictures](pictures.md) has all of it, with galleries and many files at once.

If a form comes back with a mistake elsewhere, the chosen files are still there. Where our scripts
can't do that, for example after the page was loaded again, the form asks to choose them again,
until someone does or saves it without them.

With {attr}`~django.contrib.admin.ModelAdmin.save_as`, "Save as new" makes a copy of
stored files too. The two objects never share one, so replacing or deleting one leaves
the other alone. The button takes the place of *Save and add another*, so
`show_save_and_add_another` hides both.

## History

The history says "Changed Unit price.", as Django's does. It can also say what it was and what it
became, so you can tell who set a wrong price and put the old one back:

> Changed Unit price.
> Unit price: ~~4.50~~ → 5.20

![A product's history, with old and new values](../_static/screenshots/history.webp)

That's off until you turn it on, because it keeps a copy of what people type:

```python
BACKROOM = {"HISTORY_VALUES": True}
```

First see which fields hold [secrets](access.md#secrets) or
[personal data](access.md#personal-data-in-the-history). Backroom leaves out a secret if it can tell
by the name, and it can't always.

The values are kept with Django's own log entry. People only see them for fields they may
see on the form. Shapes on a [map](maps.md) are left out, and long texts are cut short.
Changes from before you turned it on only have the names of the fields, as in
Django.

## A save that can't get through

In Django's admin, saving after the login ran out leads to the log-in page, and what you
typed is gone. Backroom warns you before you lose work.

Before a form is sent, the page checks that there's a connection and that the user is
still logged in. If not, it says so and keeps everything they typed, chosen files
included. The same happens if your own middleware or `admin_view()` leads somewhere else
first, for example to confirm the password: the page asks at the form's own address, with
`GET`, before it sends anything. If the server then runs into an error or refuses the form, the page stays as it
is and links to the server's answer. If the connection breaks before the answer comes, it
says that this may or may not have been saved. The same goes for pop-ups and for
[buttons that do something with one object](actions.md). Pressing a button twice sends
the form once.

If someone else has logged in in the same browser meanwhile, nothing is saved, so that
the change doesn't end up under their name.

A form with mistakes in it comes back with status
422, not 200, which matters to tests of your own.

The check is for every form with `method="post"` on a page that extends
`backroom/base.html`. Add `data-unchecked` to a form to leave it out.

### What a failed save leaves behind

An object, its rows, its relations and the entry in the history are saved in one transaction, as in
Django's admin. If anything fails on the way, also in your own `save_model()` or `save_related()`, none
of it is stored, and what they typed can be sent again. Some things are outside of that, in Django's
admin too:

- A file that was uploaded stays in the storage, though nothing points to it. The old file stays as well.
- Mail and calls to other services can't be taken back. Start them in
  {func}`~django.db.transaction.on_commit`, which only runs once everything is stored.
- A second database has transactions of its own.
- Some constraints are only checked at the very end. If one fails there, nothing is stored and the page
  says so, but the next page may still show Django's message that it was changed.
- If the answer got lost after the save, sending the form again adds its new rows, or a new object, a second
  time. So look at the stored version first, as the message says.
- If someone deletes the object in the instant between the check that it's there and `save()`, Django adds it again.

## When two people edit the same object

In Django's admin, the second one to save silently undoes what the first one did. Here, say
you and a colleague have the same order open, and they save first:

- What only they changed stays as they saved it, even though your form still shows the
  old value. After saving, a message says what that was: the order may have been shipped
  meanwhile. It also says so if you both entered the same, such as a new stock level that
  should have counted two deliveries.
- What you both changed is up to you. Nothing is saved yet. The form comes back, names
  the field and shows what's stored now. Saving again replaces that with yours.

Rows of an inline work the same way, and the message names the row. Rows they added stay.
If they deleted one that you had changed, it stays deleted, and you're told so first.

A node in a tree of [django-treebeard](lists.md#trees) that they moved
stays where they put it, unless you move it too. Then it goes where you say, without a
question.

A box can also show what's stored somewhere else, such as a text in another language or the members of a
group. That works the same way if your form reads the value for the object, in `initial` or in its
`__init__()`, as django-parler's does, or if the field is a relation that keeps its text in another table and
its box looks the text up. In the rows of an inline, such boxes can't be compared: what you
send counts, and the message asks you to check them.

Two saves at almost the same instant can still overwrite each other, because nothing is locked
between the check and the save.

![A message above the form says that someone changed the order lines](../_static/screenshots/conflict.webp)

[While the form is open](live.md), it says who else has it open and whether they saved.

This works by itself and needs no version field. It's the same for edits made
[in the list](lists.md#editing-in-the-list). [Buttons for one object](actions.md) don't
run if the object has changed since the page was opened: they show it as it is now, and
pressing again goes ahead.

If someone takes away your permission to change something while you have it open, such as the
order's lines, the form says that these changes can't be saved. Saving again saves the rest.

## Saving from your own code

The hooks are called in the same order as in Django:
`save_form()`,
{meth}`~django.contrib.admin.ModelAdmin.save_model`,
{meth}`~django.contrib.admin.ModelAdmin.save_related` and
{meth}`~django.contrib.admin.ModelAdmin.save_formset`, then
{meth}`~django.contrib.admin.ModelAdmin.response_add` or
{meth}`~django.contrib.admin.ModelAdmin.response_change`. Everything runs in one
transaction.
