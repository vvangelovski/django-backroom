from django.contrib import admin

from .models import Author, Book, Letter, Loan


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    search_fields = ["name"]


class LoanInline(admin.TabularInline):
    model = Loan
    extra = 1


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "price"]
    list_select_related = ["author"]
    search_fields = ["title"]
    autocomplete_fields = ["author"]
    inlines = [LoanInline]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        Letter.objects.create(book=obj, text=f"{request.user} saved {obj}")
