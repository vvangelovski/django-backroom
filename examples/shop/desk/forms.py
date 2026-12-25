from django import forms
from shop.models import Category, Order

from .models import Note


class StatusForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ["status"]


class NoteForm(forms.ModelForm):
    class Meta:
        model = Note
        fields = ["text"]


class RaiseForm(forms.Form):
    percent = forms.DecimalField(min_value=-50, max_value=100)
    category = forms.ModelChoiceField(
        Category.objects, required=False, empty_label="All"
    )
