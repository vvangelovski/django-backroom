"""
The help desk of an agency that works for several clients.

Who may see what is decided here, by ``visible_to()``. The admin, the home page and the
attachments all ask it, so there's one place to read, and one to change.
"""

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from django.utils.formats import date_format


class ClientQuerySet(models.QuerySet):
    def visible_to(self, user):
        """All for the agency's admin, else their own company, or those they look after."""
        if user.is_superuser:
            return self
        if user.is_client:
            return self.filter(pk=user.client_id)
        return self.filter(agents=user)


class Client(models.Model):
    """A company that the agency works for."""

    name = models.CharField(max_length=100, unique=True)
    agents = models.ManyToManyField(
        "User",
        blank=True,
        related_name="looks_after",
        help_text="Who at the agency sees this client's tickets. An agency admin always does.",
    )

    objects = ClientQuerySet.as_manager()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PeopleManager(UserManager):
    def agency(self):
        return self.filter(client=None, is_staff=True, is_active=True)


class User(AbstractUser):
    """Everyone who signs in: people of the agency, and people of its clients."""

    client = models.ForeignKey(
        Client,
        # Without a client, they'd count as someone from the agency.
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="people",
        help_text="The company they work for. Empty for people of the agency.",
    )

    objects = PeopleManager()

    def __str__(self):
        return self.get_full_name() or self.username

    def clean(self):
        super().clean()
        if self.client_id and self.pk and self.looks_after.exists():
            # They'd lose the tickets they're assigned to, and keep a colleague's view.
            raise ValidationError(
                {"client": "They look after clients. Take them off those first."}
            )

    @property
    def is_client(self):
        return self.client_id is not None and not self.is_superuser


class ProjectQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self.filter(client__in=Client.objects.visible_to(user))


class Project(models.Model):
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="projects"
    )
    name = models.CharField(max_length=100)

    objects = ProjectQuerySet.as_manager()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TicketQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self.filter(project__in=Project.objects.visible_to(user))

    def unsolved(self):
        return self.exclude(status=Ticket.Status.SOLVED)


class Ticket(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        OPEN = "open", "In progress"
        WAITING = "waiting", "Answered"
        SOLVED = "solved", "Solved"

    class Priority(models.IntegerChoices):
        LOW = 1, "Low"
        NORMAL = 2, "Normal"
        HIGH = 3, "High"
        URGENT = 4, "Urgent"

    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name="tickets"
    )
    subject = models.CharField(max_length=150)
    description = models.TextField(help_text="What happened, and what did you expect?")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.NEW, db_index=True
    )
    priority = models.PositiveSmallIntegerField(
        choices=Priority.choices, default=Priority.NORMAL
    )
    assignee = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name="assigned"
    )
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="tickets", editable=False
    )
    created = models.DateTimeField(default=timezone.now, editable=False)

    objects = TicketQuerySet.as_manager()

    class Meta:
        ordering = ["-pk"]

    def __str__(self):
        return f"#{self.pk} {self.subject}"

    def clean(self):
        if self.assignee_id is None or self.project_id is None:
            return
        if not Project.objects.visible_to(self.assignee).filter(pk=self.project_id):
            raise ValidationError(
                {"assignee": f"{self.assignee} doesn't look after this client."}
            )

    def answered(self, by):
        """Whoever didn't write the last reply is the one to do something."""
        if not by.is_client:
            self.status = self.Status.WAITING
        elif self.status != self.Status.NEW:
            self.status = self.Status.OPEN
        self.save(update_fields=["status"])


MOST_MEGABYTES = 10


def check_size(file):
    if file.size > MOST_MEGABYTES * 1024 * 1024:
        raise ValidationError(f"Files can have up to {MOST_MEGABYTES} MB.")


@deconstructible
class PrivateStorage(FileSystemStorage):
    """Files that are only sent after ``TicketAdmin.attachment()`` has looked who asks."""

    def url(self, name):
        return reverse("admin:tickets_ticket_attachment", args=[name])


class ReplyQuerySet(models.QuerySet):
    def visible_to(self, user):
        replies = self.filter(ticket__in=Ticket.objects.visible_to(user))
        return replies.exclude(is_internal=True) if user.is_client else replies


class Reply(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="replies", editable=False
    )
    text = models.TextField(blank=True)
    attachment = models.FileField(
        blank=True,
        upload_to="attachments/%Y/%m",
        storage=PrivateStorage(),
        validators=[check_size],
    )
    is_internal = models.BooleanField("hidden from client", default=False)
    created = models.DateTimeField(default=timezone.now, editable=False)

    objects = ReplyQuerySet.as_manager()

    class Meta:
        ordering = ["created", "pk"]
        verbose_name_plural = "replies"

    def __str__(self):
        when = date_format(timezone.localtime(self.created), "SHORT_DATETIME_FORMAT")
        kind = ", internal note" if self.is_internal else ""
        return f"{self.author}, {when}{kind}"

    def clean(self):
        if not self.text and not self.attachment:
            raise ValidationError("Write something, or attach a file.")
