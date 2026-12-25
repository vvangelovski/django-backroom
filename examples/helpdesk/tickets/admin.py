"""
Plain Django admin code. All that Backroom adds are the options ``status_labels``,
``row_details``, ``row_actions`` and ``object_actions``, and two filters.

``OwnAdmin`` keeps clients apart. Each comment that starts with "Clients:" is about a way
around it that's easy to miss.
"""

import csv
from functools import partial

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404, HttpResponse
from django.urls import path
from django.utils import timezone
from django.utils.formats import date_format

from backroom.actions import action
from backroom.filters import AutocompleteFilter, MultipleChoiceFilter

from .models import Client, Project, Reply, Ticket, User

admin.site.site_header = "Agency help desk"
admin.site.index_title = "Overview"
admin.site.site_url = None  # There are no public pages.


class OwnAdmin:
    """Only what the user may see: in the lists and forms, and in the choices of a form."""

    def get_queryset(self, request):
        return super().get_queryset(request).visible_to(request.user)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Clients: the page only offers their own projects, but the browser could send the
        # number of another. This is what refuses it.
        related = db_field.related_model
        if related in (Client, Project):
            kwargs["queryset"] = related.objects.visible_to(request.user)
        elif related is User:
            kwargs["queryset"] = User.objects.agency()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ReplyInline(OwnAdmin, admin.StackedInline):
    model = Reply
    extra = 1

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("author")

    def get_fields(self, request, obj=None):
        fields = ["text", "attachment"]
        return fields if request.user.is_client else [*fields, "is_internal"]

    # What was said stays.

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "text":
            kwargs["help_text"] = "It can’t be changed once it’s sent."
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReplyDetails(ReplyInline):
    """The same, to read in an opened row of the list."""

    readonly_fields = ["author", "created"]

    def get_fields(self, request, obj=None):
        return ["author", "created", *super().get_fields(request, obj)]


class FileInline(ReplyInline):
    """Files for a new ticket. Each becomes a reply, which can be a file by itself."""

    verbose_name = "file"

    def get_fields(self, request, obj=None):
        return ["attachment"]


@admin.register(Ticket)
class TicketAdmin(OwnAdmin, admin.ModelAdmin):
    inlines = [ReplyInline]
    autocomplete_fields = ["project"]
    radio_fields = {"status": admin.HORIZONTAL, "priority": admin.HORIZONTAL}
    list_select_related = ["project__client", "assignee", "created_by"]
    date_hierarchy = "created"
    actions = ["solve_all", "export"]
    row_actions = ["take"]
    object_actions = ["take", "solve", "reopen", "hide"]
    row_details = ["description", ReplyDetails]
    status_labels = {
        "status": {
            Ticket.Status.NEW: "info",
            Ticket.Status.OPEN: "warning",
            Ticket.Status.WAITING: "neutral",
            Ticket.Status.SOLVED: "success",
        },
        "priority": {
            Ticket.Priority.HIGH: "warning",
            Ticket.Priority.URGENT: "danger",
        }.get,
    }

    # The list

    def get_queryset(self, request):
        # Clients: without the filter, the date would tell them of an internal note.
        public = Q(replies__is_internal=False)
        tickets = super().get_queryset(request)
        return tickets.annotate(last_reply=Max("replies__created", filter=public))

    def get_list_display(self, request):
        # Who it's from: a client knows that, and the agency wants to.
        origin = "project" if request.user.is_client else "client"
        people = ["reported_by", "assignee"]
        return ["__str__", origin, "status", "priority", *people, "last_reply"]

    def get_list_filter(self, request):
        # Clients: an ordinary filter for a relation lists the projects of every client.
        filters = [
            ("status", MultipleChoiceFilter),
            ("priority", MultipleChoiceFilter),
            ("project", AutocompleteFilter),
        ]
        if not request.user.is_client:
            filters += [
                ("project__client", AutocompleteFilter),
                ("assignee", admin.RelatedOnlyFieldListFilter),
            ]
        return filters

    def get_search_fields(self, request):
        fields = ["=pk", "subject", "description", "created_by__first_name"]
        fields += ["created_by__last_name", "created_by__username"]
        # Clients: by trying words, they'd find out what's in an internal note.
        return fields if request.user.is_client else [*fields, "replies__text"]

    def get_search_results(self, request, queryset, term):
        found, has_doubles = super().get_search_results(request, queryset, term)
        if term and request.user.is_client:
            replies = Reply.objects.visible_to(request.user)
            said = replies.filter(text__icontains=term).values("ticket")
            either = Q(pk__in=found.order_by().values("pk")) | Q(pk__in=said)
            return queryset.filter(either), False
        return found, has_doubles

    @admin.display(description="Reported by", ordering="created_by__first_name")
    def reported_by(self, obj):
        return str(obj.created_by)

    @admin.display(ordering="project__client")
    def client(self, obj):
        return obj.project.client

    @admin.display(ordering="last_reply")
    def last_reply(self, obj):
        # Short, and with the minute: a second reply on the same day is news as well.
        when = obj.last_reply
        return when and date_format(timezone.localtime(when), "j M, H:i")

    # The form

    def get_fields(self, request, obj=None):
        fields = ["project", "subject", "description", "priority"]
        if obj is None and request.user.is_client:
            return fields
        return [*fields, "status", "assignee"]

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return []
        if request.user.is_client:
            # Until someone works on it, they can still put right what they wrote.
            is_untouched = obj.status == Ticket.Status.NEW and obj.assignee_id is None
            if is_untouched and obj.created_by == request.user:
                return ["project", "status", "assignee"]
            return self.get_fields(request, obj)
        # In a project of another client, that client could read all of it.
        return ["project"]

    def get_inlines(self, request, obj):
        return [FileInline] if obj is None else self.inlines

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        for row in formset.extra_forms:
            row.instance.author = request.user
        super().save_formset(request, form, formset, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        replies = [reply for formset in formsets for reply in formset.new_objects]
        is_answer = change and any(not reply.is_internal for reply in replies)
        if is_answer and "status" not in form.changed_data:
            form.instance.answered(by=request.user)

    # Clients: they can open the history, and are told live when it gets longer. So internal
    # notes aren't written to it.

    def construct_change_message(self, request, form, formsets, add=False):
        for formset in formsets:
            formset.new_objects = [
                reply for reply in formset.new_objects if not reply.is_internal
            ]
        return super().construct_change_message(request, form, formsets, add)

    def log_change(self, request, obj, message):
        if message:
            return super().log_change(request, obj, message)

    # Actions

    def get_actions(self, request, action_location=None):
        # Django 6.1 has the second argument, and warns if it's missing here.
        location = {"action_location": action_location} if action_location else {}
        actions = super().get_actions(request, **location)
        if request.user.is_client or not self.has_change_permission(request):
            return actions
        for agent in User.objects.agency():
            name = f"assign_to_{agent.pk}"
            label = f"Assign to {agent}".replace("%", "%%")
            actions[name] = (partial(assign, agent), name, label)
        return actions

    @admin.action(description="Export as CSV", permissions=["view"])
    def export(self, request, queryset):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="tickets.csv"'
        rows = csv.writer(response)
        rows.writerow(["Number", "Subject", "Client", "Project", "Status", "Created"])
        for ticket in queryset.select_related("project__client"):
            project = ticket.project
            texts = [ticket.subject, project.client.name, project.name]
            created = timezone.localtime(ticket.created).strftime("%Y-%m-%d %H:%M")
            rows.writerow(
                [
                    ticket.pk,
                    *map(as_text, texts),
                    ticket.get_status_display(),
                    created,
                ]
            )
        return response

    def has_take_permission(self, request, obj=None):
        if request.user.is_client or not self.has_change_permission(request, obj):
            return False
        return obj is None or (
            obj.assignee_id is None and obj.status != Ticket.Status.SOLVED
        )

    @action(description="Take", permissions=["take"])
    def take(self, request, obj):
        obj.assignee = request.user
        obj.save(update_fields=["assignee"])
        self.log_change(request, obj, f"Assigned to {request.user}.")
        self.message_user(request, f"{obj} is yours.")

    def has_solve_permission(self, request, obj=None):
        is_unsolved = obj is None or obj.status != Ticket.Status.SOLVED
        return is_unsolved and self.has_change_permission(request, obj)

    @action(description="Mark as solved", permissions=["solve"])
    def solve(self, request, obj):
        obj.status = Ticket.Status.SOLVED
        obj.save(update_fields=["status"])
        self.log_change(request, obj, "Marked as solved.")
        self.message_user(request, f"{obj} is solved.")

    @admin.action(description="Mark as solved", permissions=["change"])
    def solve_all(self, request, queryset):
        unsolved = list(queryset.unsolved())
        for ticket in unsolved:
            ticket.status = Ticket.Status.SOLVED
            ticket.save(update_fields=["status"])
            self.log_change(request, ticket, "Marked as solved.")
        self.message_user(request, f"{len(unsolved)} solved.")

    def has_reopen_permission(self, request, obj=None):
        is_solved = obj is None or obj.status == Ticket.Status.SOLVED
        return is_solved and self.has_change_permission(request, obj)

    @action(description="Reopen", permissions=["reopen"])
    def reopen(self, request, obj):
        obj.status = Ticket.Status.OPEN
        obj.save(update_fields=["status"])
        self.log_change(request, obj, "Reopened.")
        self.message_user(request, f"{obj} is open again. Say why in a reply.")

    def last_words(self, request, obj):
        """The user's own reply, if nobody has said anything since."""
        last = obj.replies.last()
        is_theirs = last and not last.is_internal and last.author == request.user
        return last if is_theirs else None

    def has_hide_permission(self, request, obj=None):
        if request.user.is_client or not self.has_change_permission(request, obj):
            return False
        return obj is None or self.last_words(request, obj) is not None

    @action(
        description="Hide my last reply",
        permissions=["hide"],
        confirm="Make your last reply an internal note? The client may have read it.",
    )
    def hide(self, request, obj):
        reply = self.last_words(request, obj)
        reply.is_internal = True
        reply.save(update_fields=["is_internal"])
        self.message_user(request, "Your last reply is an internal note now.")

    # Attachments

    def get_urls(self):
        view = self.admin_site.admin_view(self.attachment)
        return [
            path("files/<path:name>", view, name="tickets_ticket_attachment"),
            *super().get_urls(),
        ]

    def attachment(self, request, name):
        reply = Reply.objects.visible_to(request.user).filter(attachment=name).first()
        if reply is None or not self.has_view_permission(request, reply.ticket):
            raise Http404
        # Always as a download. In the browser, an uploaded page could act as whoever opens it.
        return FileResponse(reply.attachment.open(), as_attachment=True)


def assign(agent, model_admin, request, queryset):
    # An agent can't open the tickets of a client they don't look after.
    theirs = set(Ticket.objects.visible_to(agent).values_list("pk", flat=True))
    done, others = 0, []
    for ticket in queryset:
        if ticket.pk not in theirs:
            others.append(f"#{ticket.pk}")
            continue
        ticket.assignee = agent
        ticket.save(update_fields=["assignee"])
        model_admin.log_change(request, ticket, f"Assigned to {agent}.")
        done += 1
    model_admin.message_user(request, f"{done} assigned to {agent}.")
    if others:
        numbers = ", ".join(others)
        text = (
            f"{agent} doesn’t look after these clients. Left as they were: {numbers}."
        )
        model_admin.message_user(request, text, "WARNING")


def as_text(value):
    """A subject such as "=1+1" would be a formula in a spreadsheet."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


class ProjectInline(admin.TabularInline):
    model = Project
    extra = 0


@admin.register(Client)
class ClientAdmin(OwnAdmin, admin.ModelAdmin):
    list_display = ["name", "unsolved"]
    search_fields = ["name"]
    filter_horizontal = ["agents"]
    inlines = [ProjectInline]

    def get_queryset(self, request):
        unsolved = Q(projects__tickets__isnull=False) & ~Q(
            projects__tickets__status=Ticket.Status.SOLVED
        )
        count = Count("projects__tickets", filter=unsolved)
        return super().get_queryset(request).annotate(unsolved=count)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "agents":
            kwargs["queryset"] = User.objects.agency()
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Whoever doesn't look after this client any more can't open its tickets either.
        tickets = Ticket.objects.filter(project__client=form.instance).unsolved()
        left = tickets.exclude(assignee=None).exclude(assignee__is_superuser=True)
        left = list(left.exclude(assignee__looks_after=form.instance))
        for ticket in left:
            ticket.assignee = None
            ticket.save(update_fields=["assignee"])
            self.admin_site._registry[Ticket].log_change(
                request, ticket, "Assigned to nobody."
            )
        if left:
            numbers = ", ".join(f"#{ticket.pk}" for ticket in left)
            text = f"Assigned to nobody now: {numbers}."
            self.message_user(request, text, "WARNING")

    @admin.display(description="Unsolved tickets", ordering="unsolved")
    def unsolved(self, obj):
        return obj.unsolved


@admin.register(Project)
class ProjectAdmin(OwnAdmin, admin.ModelAdmin):
    list_display = ["name", "client"]
    search_fields = ["name", "client__name"]
    autocomplete_fields = ["client"]

    def get_readonly_fields(self, request, obj=None):
        # As with a ticket: the new client could read what the old one wrote.
        return ["client"] if obj and obj.tickets.exists() else []


@admin.register(User)
class PersonAdmin(UserAdmin):
    """For agency admins. Nobody else has the permissions."""

    list_display = ["username", "first_name", "last_name", "client", "is_active"]
    list_filter = [("client", AutocompleteFilter), "groups", "is_active"]
    autocomplete_fields = ["client"]
    fieldsets = [
        *UserAdmin.fieldsets[:2],
        ("Works for", {"fields": ["client"]}),
        *UserAdmin.fieldsets[2:],
    ]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Read again, because permissions are remembered.
        person = User.objects.get(pk=form.instance.pk)
        if person.is_staff and person.has_perm("tickets.view_ticket"):
            if person.client is None and person.groups.filter(name="Clients").exists():
                text = "is a client without a company. Choose one under Works for."
                self.message_user(request, f"{person} {text}", "WARNING")
            return
        if person.is_active:
            text = "can’t use the help desk yet. Tick Staff status and choose a group."
            self.message_user(request, f"{person} {text}", "WARNING")
