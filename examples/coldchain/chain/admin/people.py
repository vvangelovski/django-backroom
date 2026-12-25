"""Customers, and who can log in."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, Q

from backroom.filters import AutocompleteFilter

from ..models import Customer, User


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    icon = "building-2"
    list_display = ["name", "contact", "phone", "batches"]
    search_fields = ["name", "contact"]

    def get_queryset(self, request):
        here = Q(goods__stays__left=None, goods__stays__isnull=False)
        count = Count("goods", filter=here, distinct=True)
        return super().get_queryset(request).annotate(batches=count)

    @admin.display(description="Batches with us", ordering="batches")
    def batches(self, customer):
        return customer.batches


@admin.register(User)
class PersonAdmin(UserAdmin):
    list_display = ["username", "first_name", "last_name", "phone", "role", "is_active"]
    list_filter = [("customer", AutocompleteFilter), "groups", "is_active"]
    search_fields = ["username", "first_name", "last_name"]
    autocomplete_fields = ["customer"]
    fieldsets = [
        *UserAdmin.fieldsets[:2],
        ("At work", {"fields": ["phone", "customer"]}),
        *UserAdmin.fieldsets[2:],
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("groups")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        person = form.instance
        has_role = "groups" in form.changed_data and person.groups.exists()
        if has_role and not person.is_staff:
            person.is_staff = True
            person.save(update_fields=["is_staff"])
            text = f"{person} can log in here now, because they have a role."
            self.message_user(request, text)
        is_outside = person.groups.filter(name="Customers").exists()
        if is_outside and not person.is_customer:
            text = f"{person} sees nothing yet. Choose the customer they work for."
            self.message_user(request, text, "WARNING")

    @admin.display(description="Role")
    def role(self, person):
        if person.is_superuser:
            return "Administrator"
        return ", ".join(group.name for group in person.groups.all())

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser or obj is None:
            return super().get_fieldsets(request, obj)
        # Colleagues only need to know who someone is and how to reach them.
        return [(None, {"fields": ["username", "first_name", "last_name", "phone"]})]
