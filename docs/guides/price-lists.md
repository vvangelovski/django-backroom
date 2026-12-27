# Importing price lists from suppliers

[django-import-export](https://django-import-export.readthedocs.io/) reads a file well if you wrote its columns
yourself. A supplier's file is harder: the headings change, prices are text, and codes lose their zeros in Excel.
This recipe catches those, on [Backroom's import page](packages.md#pages-that-backroom-replaces) and in Django's
admin alike.

It needs django-import-export 4, and `django-import-export[xlsx]` for Excel files.

## What goes wrong without it

| In the file | What django-import-export does |
| --- | --- |
| **The price column has a new heading** | **It imports the rest and keeps every old price.** The page still says how many products were updated |
| `7185` where you have `007185` | Adds a second product |
| The same product twice, with two prices | The later one wins |
| `12,50` as text | Refuses the file, with an error meant for developers |
| A title above the headings | Refuses the file, because the headings aren't in the first line |

## The recipe

It's written for a `Product` with a `supplier`, a `code` that each supplier uses once, a `name` and a `price`:

```python
import re
from collections import Counter
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from import_export.admin import ImportExportModelAdmin
from import_export.fields import Field
from import_export.resources import ModelResource
from import_export.widgets import ForeignKeyWidget

from .models import Product, Supplier


class PriceList(ModelResource):
    """A supplier's price list. Subclass it for each supplier."""

    supplier_name = None
    code_length = 0
    # The headings that this supplier has used for each field, in small letters.
    headings = {}

    supplier = Field("supplier", "supplier", ForeignKeyWidget(Supplier, "name"))

    class Meta:
        model = Product
        fields = ["supplier", "code", "name", "price"]
        import_id_fields = ["supplier", "code"]
        clean_model_instances = True
        skip_unchanged = True

    def before_import(self, dataset, **kwargs):
        lines = [dataset.headers or [], *dataset]
        dataset.wipe()
        start, columns = self.find_headings(lines)
        dataset.headers = ["supplier", *self.headings]
        for line in lines[start + 1 :]:
            values = [line[column] for column in columns]
            # Only one cell filled in: a title between the products, or a footnote.
            if sum(value not in (None, "") for value in values) > 1:
                values = dict(zip(self.headings, values))
                values["code"] = self.clean_code(values["code"])
                dataset.append([self.supplier_name, *values.values()])
        counts = Counter(dataset["code"])
        self.twice = {code for code, count in counts.items() if count > 1}

    def find_headings(self, lines):
        best = list(self.headings)
        for number, line in enumerate(lines[:20]):
            cells = [str(cell or "").strip().lower() for cell in line]
            found = {
                field: cells.index(name)
                for field, names in self.headings.items()
                for name in names
                if name in cells
            }
            missing = [field for field in self.headings if field not in found]
            if not missing:
                return number, [found[field] for field in self.headings]
            best = min(best, missing, key=len)
        raise ValueError(f"No column found for: {', '.join(best)}.")

    def clean_code(self, code):
        code = str(code or "").strip()
        return code.zfill(self.code_length) if code.isdigit() else code

    def before_import_row(self, row, **kwargs):
        mistakes = {}
        if not row["code"]:
            mistakes["code"] = "There is no code."
        elif row["code"] in self.twice:
            mistakes["code"] = "This product is in the file more than once."
        try:
            row["price"] = self.clean_price(row["price"])
        except ValueError as error:
            mistakes["price"] = str(error)
        if mistakes:
            raise ValidationError(mistakes)

    def clean_price(self, price):
        text = str("" if price is None else price).strip()
        if not text:
            raise ValueError("There is no price.")
        if isinstance(price, str) and re.fullmatch(
            r"(\d+|\d{1,3}(\.\d{3})+),\d{1,2}", text
        ):  # 12,50 and 1.249,00
            text = text.replace(".", "").replace(",", ".")
        elif isinstance(price, str) and not re.fullmatch(r"\d+(\.\d{1,2})?", text):
            raise ValueError(f"“{text}” isn’t a price that can be read for certain.")
        return Decimal(text)


class NordlysPriceList(PriceList):
    supplier_name = "Nordlys"
    code_length = 6
    headings = {
        "code": ["item no", "art. no."],
        "name": ["description", "product"],
        "price": ["unit price", "net eur"],
    }

    class Meta(PriceList.Meta):
        name = "Nordlys price list"


class OurProducts(ModelResource):
    """To export everything before an import, and to bring it back."""

    class Meta:
        model = Product
        name = "Our products"
        skip_unchanged = True


@admin.register(Product)
class ProductAdmin(ImportExportModelAdmin):
    resource_classes = [NordlysPriceList, OurProducts]
```

With a mistake in it, the whole file is refused, and the page lists the rows. Someone corrects them in a copy of the
file, or takes them out, and chooses it again. Nothing is stored in between. The numbers on the page count
products, not lines of the file, so look for the code.

- **A new heading** is refused by name: "No column found for: price." Add it to `headings`, in small letters. That
  still takes a developer.
- **Another supplier** is a subclass with a name of its own, and one more entry in `resource_classes`. The page asks
  which one to use.
- **`code_length`** is only for codes that are all equally long. Leave it out if `17` and `0017` could be two
  products. Nothing is filled up then.
- **`1.180` and `1,180` as text are refused,** since they could be a thousand or a little over one.

### Only prices, no new products

If a list should only change what you have, refuse the rest. It catches a mistyped code as well:

```python
class NordlysPrices(NordlysPriceList):
    def init_instance(self, row=None):
        raise ValidationError({"code": "We don’t have this product yet."})
```

## Before you hand it over

- **Decide who may import.** By default, [everyone who may see the list](packages.md#pages-that-backroom-replaces).
- **Keep a way back.** An import has no undo, and its line in the history doesn't show the old price. Export the
  products as *Our products* first. Importing that file again brings the old prices back, but overwrites what was
  changed since, and products that were added stay.
  [django-simple-history](packages.md#pages-that-backroom-replaces) keeps every earlier version.
- **Check the numbers.** The message after an import says how many products are new. More than you expected often
  means that codes didn't match.

## What it doesn't do

- An Excel file is read from the sheet that was open when it was saved. Open the one with the prices, and save.
- In a CSV file, the headings have to be in the first line, with commas between the columns. Save anything else as
  `.xlsx` first.
- It doesn't convert prices per case, or other currencies.
- Rows can't be corrected on the page.
