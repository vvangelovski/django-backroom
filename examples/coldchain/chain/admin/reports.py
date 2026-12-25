"""Reports, which nobody can change once they are signed."""

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html_join

from backroom.actions import action
from backroom.dashboard import Chart
from backroom.filters import DateRangeFilter, MultipleChoiceFilter

from .. import reports
from ..models import Report
from .sensors import start_export


class ReportForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Neither is in the form of those who only read it.
        if self.instance._state.adding:
            for name in ("since", "until"):
                self.fields[name].required = False
            self.fields["until"].help_text = "Leave both empty for the whole time."
        if "remarks" in self.fields:
            self.fields[
                "remarks"
            ].help_text = "The customer reads this. Say why, if something was outside."

    def clean(self):
        data = super().clean()
        goods = data.get("goods")
        whole = goods and reports.whole_time(goods)
        if goods and not whole:
            self.add_error("goods", "They never arrived, so nothing was measured.")
        if self.errors:
            return data
        since = data["since"] = data.get("since") or whole[0]
        until = data["until"] = data.get("until") or whole[1]
        if since < whole[0]:
            self.add_error("since", f"They arrived on {reports.moment(whole[0])}.")
        if goods.here is None and until > whole[1]:
            self.add_error("until", f"They left on {reports.moment(whole[1])}.")
        if since and until and until <= since:
            self.add_error("until", "This has to be after the start.")
        if until and until > timezone.now():
            self.add_error("until", "Nobody knows yet how warm it will be.")
        if self.errors:
            return data
        if not self.instance.contents or {"since", "until", "goods"} & set(
            self.changed_data
        ):
            self.instance.contents = reports.measure(goods, since, until)
        problem = reports.objection(
            self.instance.contents, data.get("verdict"), data.get("remarks")
        )
        if problem:
            self.add_error(*problem)
        return data


class SignedFilter(admin.SimpleListFilter):
    title = "signature"
    parameter_name = "signature"

    def lookups(self, request, model_admin):
        return [("yes", "Signed"), ("no", "Still to be signed")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(signed=None)
        if self.value() == "no":
            return queryset.filter(signed=None)
        return queryset


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    form = ReportForm
    icon = "file-text"
    list_display = ["goods", "period", "found", "verdict", "signature"]
    list_select_related = ["goods__range", "signed_by"]
    search_fields = ["goods__product", "goods__batch"]
    autocomplete_fields = ["goods"]
    radio_fields = {"verdict": admin.VERTICAL}
    object_actions = ["sign", "export", "correct"]
    status_labels = {
        "verdict": {
            Report.Verdict.KEPT: "success",
            Report.Verdict.USABLE: "warning",
            Report.Verdict.SPOILED: "danger",
        }.get,
        "signature": lambda text: None if text else "neutral",
    }

    def get_queryset(self, request):
        newer = Report.objects.filter(replaces=OuterRef("pk")).exclude(signed=None)
        found = super().get_queryset(request).visible_to(request.user)
        return found.annotate(replaced_by=Subquery(newer.values("pk")[:1]))

    def get_list_filter(self, request):
        filters = [("verdict", MultipleChoiceFilter), ("signed", DateRangeFilter)]
        return filters if request.user.is_customer else [SignedFilter, *filters]

    def get_fieldsets(self, request, obj=None):
        about = ["goods", ("since", "until")]
        if obj is None:
            return [(None, {"fields": about})]
        result = ["verdict", "remarks"]
        if obj.replaces_id or obj.replaced_by:
            about.append("replacement")
        if obj.signed:
            result += ["signature", "untouched"]
        return [
            (None, {"fields": about}),
            ("What was measured", {"fields": ["measured"]}),
            ("Result", {"fields": result}),
        ]

    readonly_fields = ["measured", "signature", "untouched", "replacement"]

    def has_change_permission(self, request, obj=None):
        allowed = super().has_change_permission(request, obj)
        return allowed and not (obj and obj.signed)

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and not (obj and obj.signed)

    def response_add(self, request, obj, post_url_continue=None):
        if {"_addanother", "_continue", "_popup"} & set(request.POST):
            return super().response_add(request, obj, post_url_continue)
        # To read it. Its result is still missing.
        self.message_user(request, "Written. Read it, and choose a result.", "SUCCESS")
        return redirect("admin:chain_report_change", obj.pk)

    @admin.display(description="Period", ordering="since")
    def period(self, report):
        since, until = map(timezone.localtime, (report.since, report.until))
        return f"{since:%d/%m/%Y} to {until:%d/%m/%Y}"

    @admin.display(description="Measured")
    def found(self, report):
        return reports.summary(report.contents)

    @admin.display(description="Signed", ordering="signed", empty_value="Not yet")
    def signature(self, report):
        if not report.signed:
            return None
        when = timezone.localtime(report.signed)
        return f"{report.signed_by}, {when:%d/%m/%Y %H:%M}"

    @admin.display(description="Other reports")
    def replacement(self, report):
        found = []
        if report.replaced_by:
            found.append((report.replaced_by, "This is out of date. It’s replaced by"))
        if report.replaces_id:
            found.append((report.replaces_id, "This one replaces"))
        lines = [
            (text, reverse("admin:chain_report_change", args=[pk]), pk)
            for pk, text in found
        ]
        return format_html_join("", '<div>{} <a href="{}">report {}</a>.</div>', lines)

    @admin.display(description="Seal")
    def untouched(self, report):
        if report.is_untouched:
            return "Nothing has changed since it was signed."
        return "Something was changed after it was signed. Don’t rely on it."

    @admin.display(description="Temperatures")
    def measured(self, report):
        return render_measured(report)

    def has_sign_permission(self, request, obj=None):
        may_sign = request.user.has_perm("chain.sign_report")
        return may_sign and (obj is None or obj.signed is None)

    @action(
        description="Sign",
        permissions=["sign"],
        confirm="Sign this report? Nobody can change it afterwards, and the customer can read it.",
    )
    def sign(self, request, report):
        if not report.verdict:
            self.message_user(request, "Choose a result and save it first.", "ERROR")
            return
        # Someone may have moved the goods, or closed an alarm, since it was written.
        found = reports.measure(report.goods, report.since, report.until)
        if found != report.contents:
            report.contents, report.verdict = found, ""
            report.save()
            text = "Not signed: the figures or alarms are different now. They’re up to date"
            text += " here, so read them again and choose the result again."
            self.message_user(request, text, "ERROR")
            return
        report.sign(request.user)
        self.log_change(request, report, "Signed.")
        self.message_user(request, "Signed. The customer can read it now.")

    def has_correct_permission(self, request, obj=None):
        is_signed = obj is None or (obj.signed and not obj.replaced_by)
        return is_signed and request.user.has_perm("chain.sign_report")

    @action(description="Correct", permissions=["correct"])
    def correct(self, request, report):
        """The signed one stays. A new one takes its place as soon as it's signed, too."""
        new = report.replacements.filter(signed=None).first()
        if new is None:
            new = reports.draft(report.goods, report.since, report.until)
            new.replaces, new.remarks = report, report.remarks
            new.save()
            self.log_change(request, report, f"To be replaced by report {new.pk}.")
        text = f"Report {report.pk} stays as it is until you sign this one."
        self.message_user(request, text)
        return redirect("admin:chain_report_change", new.pk)

    def has_export_permission(self, request, obj=None):
        return request.user.has_perm("chain.view_reading")

    @action(description="Export the readings", permissions=["export"])
    def export(self, request, report):
        start_export(request, reports.readings(report))

    def get_object_links(self, request, obj):
        links = super().get_object_links(request, obj)
        return [
            *links,
            ("To print", reverse("admin:chain_report_print", args=[obj.pk])),
        ]

    def get_urls(self):
        view = self.admin_site.admin_view(self.print_view)
        return [
            path("<int:pk>/print/", view, name="chain_report_print"),
            *super().get_urls(),
        ]

    def print_view(self, request, pk):
        report = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_view_permission(request, report):
            raise PermissionDenied
        context = {
            "title": str(report),
            "report": report,
            "measured": render_measured(report),
            "signature": self.signature(report),
            "seal": self.untouched(report) if report.signed else "",
        }
        return TemplateResponse(request, "chain/report.html", context)


def render_measured(report):
    found = report.contents
    if not found:
        return ""
    lines = found["chart"]
    chart = Chart(
        "",
        labels=lines["labels"],
        series={
            "Highest": lines["highest"],
            "Lowest": lines["lowest"],
            "Allowed at most": [found["limits"][1]] * len(lines["labels"]),
            "Allowed at least": [found["limits"][0]] * len(lines["labels"]),
        },
        note=f"In °C. Allowed is {found['allowed']}.",
    )
    context = {"found": found, "part": chart, "summary": reports.summary(found)}
    return render_to_string("chain/measured.html", context)
