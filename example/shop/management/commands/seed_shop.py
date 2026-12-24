import datetime
import random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from shop.models import (
    Category,
    Customer,
    Order,
    OrderLine,
    Product,
    Shipper,
    Supplier,
    Tag,
)

PRODUCTS = {
    "Drinks": ["Mountain tea", "Cold brew", "Elderflower cordial", "Plum juice"],
    "Condiments": ["Ajvar", "Fig mustard", "Chilli honey", "Walnut pesto"],
    "Dairy": ["Smoked cheese", "Sheep yoghurt", "Aged gouda", "Whipped feta"],
    "Bakery": ["Rye loaf", "Seeded crackers", "Almond biscuits", "Flatbread"],
    "Produce": ["Dried figs", "Roasted peppers", "Wild mushrooms", "Olives"],
    "Seafood": ["Smoked trout", "Tinned sardines", "Salt cod", "Squid ink"],
}


class Command(BaseCommand):
    help = "Fill the example shop with repeatable sample data."

    @transaction.atomic
    def handle(self, **options):
        if Category.objects.exists():
            raise CommandError("The shop already has data.")
        pick = random.Random(1)
        # Orders for the last six months, up to yesterday.
        start = timezone.localdate() - datetime.timedelta(178)

        tags = [
            Tag.objects.create(name=name)
            for name in ["Organic", "Vegan", "Gluten free", "Seasonal"]
        ]
        suppliers = [
            Supplier.objects.create(name=name, country=country)
            for name, country in [
                ("Vardar Foods", "North Macedonia"),
                ("Nordlys Provisions", "Norway"),
                ("Casa Miravent", "Spain"),
                ("Harbour & Pine", "Canada"),
            ]
        ]
        shippers = [
            Shipper.objects.create(name=name)
            for name in ["Quick Parcel", "Overland Freight"]
        ]
        customers = [
            Customer.objects.create(company=company, city=city, country=country)
            for company, city, country in [
                ("The Corner Larder", "Leeds", "United Kingdom"),
                ("Bistro Lumen", "Lyon", "France"),
                ("Kantine Ost", "Leipzig", "Germany"),
                ("Green Fork", "Portland", "United States"),
                ("Trattoria Sole", "Bari", "Italy"),
            ]
        ]
        products = []
        for category_name, names in PRODUCTS.items():
            category = Category.objects.create(
                name=category_name, slug=slugify(category_name)
            )
            for name in names:
                product = Product.objects.create(
                    name=name,
                    category=category,
                    supplier=pick.choice(suppliers),
                    unit_price=pick.randrange(200, 3000) / 100,
                    units_in_stock=pick.randrange(0, 120),
                    status=pick.choice(
                        [value for value, _label in Product.Status.choices]
                    ),
                    available_from=start + datetime.timedelta(pick.randrange(90)),
                )
                product.tags.set(pick.sample(tags, pick.randrange(3)))
                products.append(product)
        for number in range(60):
            ordered = start + datetime.timedelta(number * 3)
            order = Order.objects.create(
                customer=pick.choice(customers),
                shipper=pick.choice(shippers),
                ordered=ordered,
                required=ordered + datetime.timedelta(14),
                shipped=ordered + datetime.timedelta(4) if number < 50 else None,
                status="shipped" if number < 50 else "open",
            )
            for product in pick.sample(products, pick.randrange(1, 5)):
                OrderLine.objects.create(
                    order=order,
                    product=product,
                    unit_price=product.unit_price,
                    quantity=pick.randrange(1, 25),
                )
        self.stdout.write(self.style.SUCCESS("The example shop is ready."))
