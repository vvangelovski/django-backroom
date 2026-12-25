"""Alarms, which are changed with buttons, and who's on call."""

from datetime import timedelta

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Case, F, OuterRef, Subquery, When
from django.db.models.functions import Substr
from django.http import FileResponse, Http404
from django.template.loader import render_to_string
from django.urls import path
from django.utils import timezone
from django.utils.timesince import timesince

from backroom.actions import action
from backroom.filters import AutocompleteFilter, DateRangeFilter, MultipleChoiceFilter

from .. import alarms
from ..charts import temperature_chart
from ..models import Alarm, Duty, Note, Place, Sensor, User, degrees
from .common import LiveMedia, WithinFilter, ask, goods_in, live_chart


class NoteInline(admin.TabularInline):
    model = Note
    verbose_name = "note"
    fields = ["text", "photo", "author", "created"]
    readonly_fields = ["created", "author"]
    extra = 1
    # What was said stays.
    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("author")

    def has_change_permission(self, request, obj=None):
        return False


class MineFilter(admin.SimpleListFilter):
    title = "with"
    parameter_name = "with"

    def lookups(self, request, model_admin):
        return [("me", "You"), ("nobody", "Nobody")]

    def queryset(self, request, queryset):
        if self.value() == "me":
            return queryset.filter(person=request.user)
        if self.value() == "nobody":
            return queryset.filter(person=None)
        return queryset


class PersonField(forms.ModelChoiceField):
    def label_from_instance(self, person):
        about = [group.name for group in person.groups.all()]
        now = timezone.now()
        if any(duty.starts <= now < duty.ends for duty in person.duties.all()):
            about.append("on call now")
        return f"{person} ({', '.join(about)})" if about else str(person)


class HandOverForm(forms.Form):
    person = PersonField(User.objects.none(), label="To")
    text = forms.CharField(
        label="What they should know", widget=forms.Textarea(attrs={"rows": 3})
    )

    def __init__(self, *args, others, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["person"].queryset = others.prefetch_related("groups", "duties")


class CloseForm(forms.ModelForm):
    class Meta:
        model = Alarm
        fields = ["cause", "measures"]
        widgets = {"measures": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cause"].required = self.fields["measures"].required = True
        if self.instance.sensor_id:
            self.fields[
                "cause"
            ].help_text = "A faulty sensor is taken out of use. Its readings stay."

    def clean_cause(self):
        cause, alarm = self.cleaned_data["cause"], self.instance
        is_faulty = cause == Alarm.Cause.SENSOR
        if is_faulty and not alarm.sensor_id:
            raise ValidationError("This alarm isn’t from a sensor.")
        if alarm.ended is None and not is_faulty:
            what = alarm.get_kind_display().lower()
            raise ValidationError(
                f"It’s still going on ({what}). Close it once it’s back to normal."
            )
        return cause


@admin.register(Alarm)
class AlarmAdmin(admin.ModelAdmin):
    """
    An alarm is changed with buttons, and what happened is told in its notes.

    Technicians work on their own alarms and may take one that nobody has. Operators have the
    permission ``manage_alarm`` and may do that with everyone's. Anyone of them can add a note.
    """

    Media = LiveMedia
    icon = "bell"
    list_display = [
        "place",
        "site",
        "kind",
        "status",
        "person",
        "started",
        "lasted",
        "furthest",
    ]
    list_filter = [
        ("status", MultipleChoiceFilter),
        MineFilter,
        ("kind", MultipleChoiceFilter),
        ("place", WithinFilter),
        ("started", DateRangeFilter),
    ]
    list_select_related = ["place__range", "person", "sensor"]
    search_fields = ["place__name", "measures", "notes__text"]
    row_actions = ["take"]
    object_actions = ["take", "hand_over", "close", "reopen"]
    row_details = ["cause", "measures", NoteInline]
    inlines = [NoteInline]
    status_labels = {
        "kind": {
            Alarm.Kind.WARM: "danger",
            Alarm.Kind.COLD: "info",
            Alarm.Kind.DOOR: "warning",
            Alarm.Kind.SILENT: "neutral",
        },
        "status": {
            Alarm.Status.NEW: "danger",
            Alarm.Status.TAKEN: "warning",
            Alarm.Status.CLOSED: "success",
        },
    }
    readonly_fields = [
        "place",
        "sensor",
        "kind",
        "status",
        "person",
        "passes_on",
        "started",
        "ended",
        "worst_value",
        "cause",
        "measures",
        "closed",
        "temperatures",
        "where",
        "goods",
    ]

    def get_queryset(self, request):
        root = Substr(OuterRef("place__path"), 1, Place.steplen)
        site = Place.objects.filter(depth=1, path=root).values("name")[:1]
        return super().get_queryset(request).annotate(site=Subquery(site))

    def get_ordering(self, request):
        return [F("closed").desc(nulls_first=True), "-started"]

    def get_fieldsets(self, request, obj=None):
        facts = ["place", "where", "sensor", "kind", "worst_value", "started", "ended"]
        work = ["status", "person"]
        if obj and obj.status == Alarm.Status.NEW:
            work.append("passes_on")
        if obj and obj.status == Alarm.Status.CLOSED:
            work += ["cause", "measures", "closed"]
        return [
            (None, {"fields": work}),
            ("What happened", {"fields": facts}),
            ("The room", {"fields": ["temperatures", "goods"]}),
        ]

    @admin.display(description="Site")
    def site(self, alarm):
        return alarm.site

    @admin.display(description="Which is in")
    def where(self, alarm):
        return alarm.place.full_name.rpartition(" › ")[0]

    @admin.display(description="Goods in there now")
    def goods(self, alarm):
        return goods_in(alarm.place)

    @admin.display(description="Worst", ordering="worst")
    def furthest(self, alarm):
        return degrees(alarm.worst)

    @admin.display(description="Worst value")
    def worst_value(self, alarm):
        if alarm.worst is None:
            return None
        return f"{degrees(alarm.worst)}, allowed was {alarm.allowed}"

    @admin.display(description="Lasted")
    def lasted(self, alarm):
        if alarm.ended is None:
            return "Still going on"
        return timesince(alarm.started, alarm.ended)

    @admin.display(description="Temperatures")
    def temperatures(self, alarm):
        if alarm.status != Alarm.Status.CLOSED or alarm.ended is None:
            return live_chart(alarm.place)
        # What happened then says more than how warm it is today.
        around = timedelta(hours=1)
        lasted = alarm.ended - alarm.started + 2 * around
        chart = temperature_chart(
            "",
            [alarm.place],
            hours=lasted.total_seconds() / 3600,
            until=alarm.ended + around,
            points=min(36, max(12, int(lasted / timedelta(minutes=6)))),
            note="From an hour before to an hour after, in °C.",
        )
        return render_to_string("backroom/dashboard/chart.html", {"part": chart})

    # Who may do what

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        """
        All that can be changed in the form are notes. Whoever has handed an alarm over may
        still have something to say about it.
        """
        allowed = super().has_change_permission(request, obj)
        return allowed and (obj is None or obj.status != Alarm.Status.CLOSED)

    def has_work_permission(self, request, obj=None):
        if not self.has_change_permission(request, obj):
            return False
        if obj is None:
            return True
        is_theirs = obj.person_id == request.user.pk
        return is_theirs or self.may_manage(request) or obj.status == Alarm.Status.NEW

    def may_manage(self, request):
        return request.user.has_perm("chain.manage_alarm")

    def save_formset(self, request, form, formset, change):
        for row in formset.extra_forms:
            row.instance.author = request.user
        super().save_formset(request, form, formset, change)

    # Buttons

    def has_take_permission(self, request, obj=None):
        is_new = obj is None or obj.status == Alarm.Status.NEW
        return is_new and self.has_work_permission(request, obj)

    @action(description="Take", permissions=["take"])
    def take(self, request, alarm):
        # Two people may press this in the same moment. Only one of them changes a row here.
        new = Alarm.objects.filter(pk=alarm.pk, status=Alarm.Status.NEW)
        if not new.update(status=Alarm.Status.TAKEN):
            alarm.refresh_from_db()
            text = f"{alarm.person or 'Someone'} was faster and has “{alarm}” now."
            self.message_user(request, text, "WARNING")
            return
        alarm.status, alarm.person = Alarm.Status.TAKEN, request.user
        alarm.passes_on = None
        alarm.save()
        self.say(request, alarm, "Taken.")
        self.message_user(request, f"“{alarm}” is yours. Nobody else is asked now.")

    @action(description="Hand over", permissions=["work"])
    def hand_over(self, request, alarm):
        others = alarms.helpers().exclude(pk=alarm.person_id)
        form = HandOverForm(
            request.POST if "text" in request.POST else None, others=others
        )
        if not form.is_valid():
            return ask(
                request,
                f"Hand over: {alarm}",
                form,
                "Hand over",
                f"They have {alarms.ANSWER_WITHIN} minutes to take it. "
                "After that, the next person on call is asked.",
            )
        person, text = form.cleaned_data["person"], form.cleaned_data["text"]
        alarm.status = Alarm.Status.NEW
        alarms.ask(alarm, person, alarm.step, timezone.now(), "Handed over.")
        self.say(request, alarm, text)
        self.message_user(request, f"{person} has been asked to take “{alarm}”.")

    def has_close_permission(self, request, obj=None):
        is_taken = obj is None or obj.status == Alarm.Status.TAKEN
        return is_taken and self.has_work_permission(request, obj)

    @action(description="Close", permissions=["close"])
    def close(self, request, alarm):
        form = CloseForm(
            request.POST if "measures" in request.POST else None, instance=alarm
        )
        if not form.is_valid():
            intro = "Quality reads this, and so may the customer."
            return ask(request, f"Close: {alarm}", form, "Close the alarm", intro)
        alarm = form.save(commit=False)
        alarm.status, alarm.closed = Alarm.Status.CLOSED, timezone.now()
        alarm.save()
        self.say(
            request, alarm, f"Closed. {alarm.get_cause_display()}: {alarm.measures}"
        )
        if alarm.cause == Alarm.Cause.SENSOR:
            Sensor.objects.filter(pk=alarm.sensor_id).update(is_on=False)
            text = f"“{alarm.sensor}” is out of use now. Turn it on again once it’s replaced."
            self.message_user(request, text, "WARNING")
        self.message_user(request, f"“{alarm}” is closed.")

    def has_reopen_permission(self, request, obj=None):
        is_closed = obj is None or obj.status == Alarm.Status.CLOSED
        return is_closed and self.may_manage(request)

    @action(
        description="Reopen",
        permissions=["reopen"],
        confirm="Open this alarm again? It’s yours then.",
    )
    def reopen(self, request, alarm):
        alarm.status, alarm.person = Alarm.Status.TAKEN, request.user
        alarm.closed = None
        alarm.save()
        self.say(request, alarm, "Opened again.")

    def say(self, request, alarm, text):
        """In the notes, where people look, and in the history, which nobody can add to."""
        Note.objects.create(alarm=alarm, author=request.user, text=text)
        self.log_change(request, alarm, text)

    # Photos

    def get_urls(self):
        view = self.admin_site.admin_view(self.photo)
        return [
            path("photos/<path:name>", view, name="chain_alarm_photo"),
            *super().get_urls(),
        ]

    def photo(self, request, name):
        note = Note.objects.filter(photo=name).select_related("alarm").first()
        if note is None or not self.has_view_permission(request, note.alarm):
            raise Http404
        return FileResponse(note.photo.open())


@admin.register(Duty)
class DutyAdmin(admin.ModelAdmin):
    icon = "phone"
    list_display = ["person", "step", "phone", "starts", "ends"]
    list_filter = [("person", AutocompleteFilter), "step"]
    list_select_related = ["person"]
    autocomplete_fields = ["person"]
    radio_fields = {"step": admin.HORIZONTAL}
    fields = ["person", "step", ("starts", "ends")]
    date_hierarchy = "starts"

    def get_ordering(self, request):
        # Tonight's first, then the days to come. What's over is at the end.
        is_over = Case(When(ends__lte=timezone.now(), then=1), default=0)
        return [is_over, "starts", "step"]

    @admin.display(description="Phone")
    def phone(self, duty):
        return duty.person.phone

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "person":
            kwargs["queryset"] = alarms.helpers()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
