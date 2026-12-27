"""The code of the recipes in docs/guides, which a test compares with it."""

from functools import partial
from threading import Thread

from django.contrib import admin
from django.db import connection, transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from import_export.admin import ExportMixin
from import_export.fields import Field
from import_export.resources import ModelResource
from notes.admin import NotesMixin

from backroom import progress
from backroom.actions import action

from .documents import as_one_pdf, delivery_note
from .models import Order, OrderLine, PreparedFile
from .work import prepare_delivery_notes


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


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    extra = 0


def run_in_thread(work, *args):
    def run():
        try:
            work(*args)
        finally:
            connection.close()  # Django only closes those of requests.

    Thread(target=run).start()


@admin.register(Order)
class OrderAdmin(NotesMixin, ExportMixin, admin.ModelAdmin):
    list_display = ["__str__", "customer", "ordered"]
    list_filter = ["customer"]
    inlines = [OrderLineInline]
    resource_classes = [OrderExport, OrderExportWithRemarks]
    object_actions = ["delivery_note"]
    actions = ["delivery_notes", "prepare_delivery_notes"]

    def get_export_resource_classes(self, request):
        if request.user.has_perm("shop.change_order"):
            return [OrderExport, OrderExportWithRemarks]
        return [OrderExport]

    @action(description="Delivery note", permissions=["view"])
    def delivery_note(self, request, obj):
        return self.pdf_response([obj], f"delivery-note-{obj.pk}.pdf")

    @admin.action(description="Delivery notes as one PDF", permissions=["view"])
    def delivery_notes(self, request, queryset):
        orders = queryset.order_by("pk").prefetch_related("lines")
        if len(orders) > 50:
            self.message_user(request, "Choose 50 orders at most.", "error")
            return None
        return self.pdf_response(orders, "delivery-notes.pdf")

    def pdf_response(self, orders, name):
        pdf = as_one_pdf([delivery_note(order) for order in orders])
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response

    @admin.action(description="Prepare delivery notes", permissions=["view"])
    def prepare_delivery_notes(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Delivery notes", total=len(keys))
        args = [job.key, request.user.pk, keys]
        transaction.on_commit(partial(run_in_thread, prepare_delivery_notes, *args))

    def get_urls(self):
        view = self.admin_site.admin_view(self.prepared_file)
        return [
            path("prepared/<int:pk>/", view, name="shop_prepared_file"),
            *super().get_urls(),
        ]

    def prepared_file(self, request, pk):
        prepared = get_object_or_404(PreparedFile, pk=pk, owner=request.user)
        return FileResponse(prepared.file.open(), as_attachment=True)
