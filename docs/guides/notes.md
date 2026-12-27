# Notes and comments on any record

Colleagues leave notes under an order, a customer or a product: "Call before noon". A note doesn't save the form
above it, and what someone already typed there stays.

![A note is typed under an order and added. It appears in the list of notes, and the rest of the page stays](../_static/screenshots/turbo-notes.webp)

[The guide to Turbo](turbo.md#notes-under-a-form) explains how this works, for one model. This recipe is an app
that serves all of them: one table, and one line in each `ModelAdmin`.

## The app

Make an app called `notes`:

```python
# notes/models.py
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class Note(models.Model):
    content_type = models.ForeignKey(ContentType, models.CASCADE)
    object_id = models.CharField(max_length=64)
    about = GenericForeignKey()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    text = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.text[:50]
```

```python
# notes/admin.py
from django import forms
from django.contrib.admin.utils import unquote
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import path, reverse

from .models import Note


class NoteForm(forms.ModelForm):
    class Meta:
        model = Note
        fields = ["text"]
        labels = {"text": "New note"}
        widgets = {"text": forms.Textarea(attrs={"rows": 3})}


class NotesMixin:
    """Notes under the form of any model. Put it before ``ModelAdmin``."""

    def notes_name(self):
        return f"{self.opts.app_label}_{self.opts.model_name}_notes"

    def get_urls(self):
        view = self.admin_site.admin_view(self.notes_view)
        return [
            path("<path:object_id>/notes/", view, name=self.notes_name()),
            *super().get_urls(),
        ]

    def change_view(self, request, object_id, form_url="", extra_context=None):
        address = reverse(
            f"admin:{self.notes_name()}",
            args=[object_id],
            current_app=self.admin_site.name,
        )
        context = {**(extra_context or {}), "notes_url": address}
        return super().change_view(request, object_id, form_url, context)

    def notes_view(self, request, object_id):
        # Only finds what this ModelAdmin's get_queryset() has for this user.
        obj = self.get_object(request, unquote(object_id))
        if obj is None:
            raise Http404
        if not self.has_view_permission(request, obj):
            raise PermissionDenied
        about = {
            "content_type": ContentType.objects.get_for_model(obj),
            "object_id": str(obj.pk),
        }
        can_add = request.user.has_perm("notes.add_note")
        form = NoteForm(request.POST or None)
        if request.method == "POST":
            if not can_add:
                raise PermissionDenied
            if form.is_valid():
                Note.objects.create(author=request.user, **about, **form.cleaned_data)
                return redirect(request.path)
        notes = Note.objects.filter(**about).select_related("author")
        return render(
            request,
            "notes/notes.html",
            {"notes": notes, "form": form, "can_add": can_add},
            status=422 if form.errors else 200,
        )
```

Two templates. The first puts a [frame](turbo.md#the-three-parts) under the form of every `ModelAdmin` that has the
mixin, and the second is what appears in it:

```html+django
{# notes/templates/backroom/form.html #}
{% extends "backroom/form.html" %}
{% block below %}
  {{ block.super }}
  {% if notes_url and original and not is_popup %}
    <section class="br-section">
      <h2>Notes</h2>
      <turbo-frame id="notes" src="{{ notes_url }}">Loading…</turbo-frame>
    </section>
  {% endif %}
{% endblock %}
```

```html+django
{# notes/templates/notes/notes.html #}
{% load backroom %}<turbo-frame id="notes">
  <ul>
    {% for note in notes %}
      <li>
        {{ note.text|linebreaksbr }}
        <span class="br-help">{{ note.author }}, {{ note.created }}</span>
      </li>
    {% empty %}
      <li>No notes yet.</li>
    {% endfor %}
  </ul>
  {% if can_add %}
    <form method="post" action="{{ request.path }}">
      {% csrf_token %}
      {% form form %}
      <button class="br-button">Add note</button>
    </form>
  {% endif %}
</turbo-frame>
```

In `INSTALLED_APPS`, `"notes"` has to come before `"backroom"`, or its `form.html` isn't found. Then run
`makemigrations notes` and `migrate`.

## Use it

Add the mixin to each `ModelAdmin` that should have notes:

```python
# shop/admin.py
from notes.admin import NotesMixin
...
class OrderAdmin(NotesMixin, ExportMixin, admin.ModelAdmin):
```

(`ExportMixin` is from [another recipe](exports.md).) And one line in the model:

```python
# shop/models.py
from django.contrib.contenttypes.fields import GenericRelation
...
    notes = GenericRelation("notes.Note")
```

**Don't skip that line.** With it, the notes go when the order is deleted. Without it they stay behind, and if the
database gives the number to another object some day, it gets them.

## Who may do what

- **Read:** whoever may see the object. The view asks the `ModelAdmin` itself, so its `get_queryset()` and
  `has_view_permission()` hold here too.
- **Write:** whoever has the permission *Can add note*, even without the right to change the object. Give it to your
  groups, because at first only superusers have it.

## What it doesn't do

- **Notes can't be edited or deleted,** so a conversation stays as it was. Register `Note` in the admin if someone
  should be able to.
- **A user who wrote one can't be deleted.** Untick **Active** instead.
- **Nobody is told.** To send a mail when a note mentions someone, do it in `notes_view()` after the note is created, with
  `transaction.on_commit()`.
- **In Django's admin** they don't show, as the template is Backroom's.
