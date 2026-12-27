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
