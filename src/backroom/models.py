from django.db import models


class Presence(models.Model):
    """
    Who has an object's form open right now. See ``live.py``.

    The user isn't a foreign key, or deleting an account would list these, and the
    table would have to be in the same database.
    """

    # As BackroomConfig.default_auto_field has it, for versions before Django 3.2.
    id = models.BigAutoField(
        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
    )
    model = models.CharField(max_length=200)
    object_id = models.CharField(max_length=200)
    user_id = models.CharField(max_length=200)
    name = models.CharField(max_length=200)
    # Which of their pages said so last. Only that one takes it back.
    page = models.CharField(max_length=40)
    is_editing = models.BooleanField(default=False)
    until = models.DateTimeField(db_index=True)
    # A digest of the model, the object and the user. Together, those three are too
    # long for an index in MySQL.
    key = models.CharField(max_length=40, unique=True)

    class Meta:
        default_permissions = ()
        indexes = [models.Index(fields=["object_id"], name="backroom_presence_object")]

    def __str__(self):
        return f"{self.name}: {self.model} {self.object_id}"


class Progress(models.Model):
    """How far something is that someone started. See ``progress.py``."""

    RUNNING, DONE, FAILED = "running", "done", "failed"

    id = models.BigAutoField(
        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
    )
    key = models.CharField(max_length=40, unique=True)
    # Not a foreign key, for the reasons above.
    user_id = models.CharField(max_length=200)
    label = models.CharField(max_length=200)
    done = models.BigIntegerField(default=0)
    total = models.BigIntegerField(null=True)
    message = models.CharField(max_length=500, default="")
    url = models.TextField(default="")
    state = models.CharField(max_length=10, default=RUNNING)
    # It ended and the user knows, or they closed it.
    is_seen = models.BooleanField(default=False)
    started_at = models.DateTimeField()
    updated_at = models.DateTimeField(db_index=True)

    class Meta:
        default_permissions = ()

    def __str__(self):
        return f"{self.label}: {self.state}"

    @property
    def is_running(self):
        return self.state == self.RUNNING
