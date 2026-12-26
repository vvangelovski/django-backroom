from django.contrib import admin
from shop.admin import ProductAdmin
from shop.models import Product

admin.site.unregister(Product)


@admin.register(Product)
class DemoProductAdmin(ProductAdmin):
    # Shown, but without a box for another file.
    readonly_fields = [*ProductAdmin.readonly_fields, "image"]
