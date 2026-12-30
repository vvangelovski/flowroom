from django.db import models


class Actor(models.Model):
    name = models.CharField(max_length=30, unique=True)
    role = models.CharField(max_length=30)
    active = models.BooleanField(default=True)


class Review(models.Model):
    domain = models.CharField(max_length=24)
    subject = models.PositiveBigIntegerField()
    title = models.CharField(max_length=90)
    definition = models.JSONField()
    policy = models.PositiveIntegerField()
    decision = models.JSONField(default=dict)
    votes = models.JSONField(default=dict)
    state = models.CharField(max_length=24, default="pending")
    generation = models.PositiveIntegerField(default=1)
    revision = models.PositiveIntegerField(default=1)
    subject_revision = models.PositiveIntegerField(null=True)


class Change(models.Model):
    review = models.ForeignKey(Review, on_delete=models.PROTECT)
    number = models.PositiveIntegerField()
    actor = models.CharField(max_length=32)
    action = models.CharField(max_length=32)
    snapshot = models.JSONField()
    command = models.CharField(max_length=80, null=True)
    payload = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["review", "number"], name="revision_unique"),
            models.UniqueConstraint(fields=["review", "command"], name="command_unique"),
        ]


class Instance(models.Model):
    key = models.CharField(max_length=120, primary_key=True)
    definition = models.JSONField()
    state = models.JSONField()
    revision = models.PositiveIntegerField()
    due = models.BigIntegerField(null=True, db_index=True)


class Entry(models.Model):
    instance = models.ForeignKey(Instance, on_delete=models.PROTECT)
    key = models.CharField(max_length=120)
    revision = models.PositiveIntegerField()
    request = models.JSONField()
    result = models.JSONField()
    actor = models.CharField(max_length=160)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["instance", "key"], name="flowroom_entry_key"),
            models.UniqueConstraint(fields=["instance", "revision"], name="flowroom_entry_rev"),
        ]


class Assignment(models.Model):
    instance = models.ForeignKey(Instance, on_delete=models.CASCADE)
    path = models.TextField()
    seat = models.CharField(max_length=80)
    due = models.BigIntegerField(null=True)

    class Meta:
        indexes = [models.Index(fields=["seat", "due", "instance"], name="flowroom_seat_due")]
