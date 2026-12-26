# Widgets

Django's admin gives fields its own widgets. Backroom swaps each for one that needs no
jQuery. Attributes you set on a widget are kept.

| Django's | Becomes |
| --- | --- |
| `AdminTextInputWidget`, `AdminTextareaWidget`, `AdminEmailInputWidget`, `AdminUUIDInputWidget` | A plain box |
| `AdminURLFieldWidget` | A box with a link to open the address |
| `AdminIntegerFieldWidget`, `AdminBigIntegerFieldWidget`, {class}`~django.forms.NumberInput` | A text box that accepts a comma or a point |
| `AdminDateWidget`, `AdminTimeWidget`, `AdminSplitDateTime` | The browser's own pickers, with *Today* and *Now* |
| `AdminFileWidget` | A file box with the current file, or a preview of a picture |
| `AdminRadioSelect` | Radio buttons, in a row or a column |
| `FilteredSelectMultiple` | Two lists with search |
| `AutocompleteSelect`, `AutocompleteSelectMultiple` | A box that searches the server |
| `ForeignKeyRawIdWidget`, `ManyToManyRawIdWidget` | An ID with a button to look it up |
| `RelatedFieldWidgetWrapper` | Buttons to add, change or view the related object |
| {class}`~django.contrib.gis.forms.widgets.OSMWidget`, {class}`~django.contrib.gis.forms.widgets.OpenLayersWidget` | [A map](../guides/maps.md) |

An {class}`~django.contrib.postgres.fields.ArrayField` gets one box for each item. Text such as "red, blue" in
one of them becomes two items, as in Django's single box, unless a stored item has a comma in it.
The browser sends them as one value, so a long list doesn't reach Django's limit of 1,000. If
the form field has a widget you chose, that stays.
Django's plain {mod}`form widgets <django.forms.widgets>` stay what they are, in our
style.

## Widgets of your own

Only Django's own classes are swapped. A subclass you wrote is there for a reason, so
it's kept as it is, including any script it needs.

Two of Django's can't work without its own scripts, so a subclass of theirs is drawn like ours, with your
`Media`, `get_context()` and the rest: `FilteredSelectMultiple` and `ForeignKeyRawIdWidget`. If yours has a
template of its own, it stays as it is, and needs a script of its own too. With a `render()` of its own, the
box with two lists gets ours from `super().render()`, and the look-up by ID stays as it is.

If your subclass of an admin widget looks out of place, base it on ours instead. They're
in `backroom.widgets` and take the same arguments as Django's:

```python
from backroom.widgets import DateInput


class DeliveryDate(DateInput):
    def __init__(self, attrs=None):
        super().__init__({"min": "2026-01-01", **(attrs or {})})
```

`ArrayInput`, `AutocompleteSelect`, `AutocompleteSelectMultiple`, `DateInput`,
`FileInput`, `NumberInput`, `RawIdInput`, `RawIdListInput`, `RelatedWidget`,
`RichTextEditor`, `SplitDateTimeInput`, `TimeInput` and `URLInput` are there.
