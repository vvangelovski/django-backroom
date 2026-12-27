# Exporting a list for a spreadsheet

[django-import-export](packages.md#pages-that-backroom-replaces) puts an **Export** button above a list. Without a
recipe, the file has every column of the table, with the names from the database. This one has the columns people ask
for, with headings they know, a total that isn't stored anywhere, and a column that only some may have.

It needs django-import-export 4, and `django-import-export[xlsx]` for Excel files. The code works in Django's admin
too.

## The recipe

An `Order` has a `customer`, a date in `ordered`, `remarks` for colleagues, and `lines` with a `quantity` and a
`unit_price`:

```python
# shop/admin.py
from import_export.admin import ExportMixin
from import_export.fields import Field
from import_export.resources import ModelResource

...


class OrderExport(ModelResource):
    number = Field("pk", "Order")
    customer = Field("customer", "Customer")
    ordered = Field("ordered", "Ordered on")
    total = Field(column_name="Total")

    class Meta:
        model = Order
        name = "Orders with totals"
        fields = ["number", "customer", "ordered", "total"]

    def dehydrate_total(self, order):
        return sum(line.quantity * line.unit_price for line in order.lines.all())

    def filter_export(self, queryset, **kwargs):
        return queryset.prefetch_related("lines")


class OrderExportWithRemarks(OrderExport):
    remarks = Field("remarks", "Remarks")

    class Meta(OrderExport.Meta):
        name = "Orders with our remarks"
        fields = [*OrderExport.Meta.fields, "remarks"]
```

```python
# shop/admin.py
@admin.register(Order)
class OrderAdmin(NotesMixin, ExportMixin, admin.ModelAdmin):
    ...
    resource_classes = [OrderExport, OrderExportWithRemarks]
    ...

    def get_export_resource_classes(self, request):
        if request.user.has_perm("shop.change_order"):
            return [OrderExport, OrderExportWithRemarks]
        return [OrderExport]
```

`NotesMixin` is from [another recipe](notes.md). Leave it out if you don't use that.

- **`Field("ordered", "Ordered on")`** is a column: what to read from the object, and the heading.
- **`dehydrate_total()`** works out the column `total`.
- **`filter_export()`** fetches the lines of all orders at once. Without it, each order costs a query of its own.
- **`Meta.name`** is what people choose from if there's more than one.

## What ends up in the file

The search and filters of the list also apply to its export. So "all orders of this customer" is: filter, then
**Export**. To export rows that someone ticks, use `ExportActionMixin` in place of `ExportMixin`: it adds the export to
**Action**, and a button to the form.

To import a file again that someone changed in Excel, the columns have to be the ones that the import expects.
Use a resource made for both, as in [the recipe for price lists](price-lists.md).

## Before you hand it over

- **Anyone who may see the list can export it,** in Django's admin too. To close that, name the permission it takes:
  `IMPORT_EXPORT_EXPORT_PERMISSION_CODE = "change"`. It applies to every model.
- **Leave out what isn't meant to travel.** A file is copied and mailed on, and no permission holds there. That's what
  `get_export_resource_classes()` is for above: who may only look gets no remarks.
- **Formulas:** a customer who calls themselves `=HYPERLINK(…)` gets a formula into your spreadsheet.
  `IMPORT_EXPORT_ESCAPE_FORMULAE_ON_EXPORT = True` takes away the `=` at the start. It also turns numbers and dates in
  Excel files into text, and leaves alone what starts with `+`, `-` or `@`. Set it if strangers fill in what you export.
- **Very long lists** take longer than a server lets a page wait. Prepare the file in
  [a long job](long-jobs.md) then.
