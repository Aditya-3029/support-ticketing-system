from django.conf import settings
from django.db import models

from accounts.fields import CIEmailField


class Ticket(models.Model):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Category(models.TextChoices):
        BUG = "bug", "Bug"
        BILLING = "billing", "Billing"
        HOW_TO = "how_to", "How-to"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        NEW = "new", "New"
        OPEN = "open", "Open"
        PENDING = "pending", "Pending"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    subject = models.CharField(max_length=200)
    seed_key = models.CharField(max_length=64, null=True, blank=True, unique=True)
    description = models.TextField()
    requester_name = models.CharField(max_length=200)
    requester_email = CIEmailField(max_length=254)
    priority = models.CharField(max_length=20, choices=Priority.choices)
    category = models.CharField(max_length=20, choices=Category.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assigned_tickets",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tickets",
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sla_cycle_number = models.PositiveIntegerField()
    sla_target_seconds = models.PositiveIntegerField()
    sla_elapsed_seconds = models.PositiveIntegerField(default=0)
    sla_running_since = models.DateTimeField(null=True, blank=True)
    # Nullable only for the moment between inserting the ticket and inserting
    # its first cycle. create_ticket sets it before the transaction commits.
    sla_cycle = models.ForeignKey(
        "tickets.SlaCycle",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(priority__in=["low", "normal", "high", "urgent"]),
                name="ticket_priority_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(category__in=["bug", "billing", "how_to", "other"]),
                name="ticket_category_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["new", "open", "pending", "resolved", "closed"]),
                name="ticket_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["assignee"], name="ticket_assignee_idx"),
            models.Index(fields=["updated_at"], name="ticket_updated_idx"),
            models.Index(fields=["created_at"], name="ticket_created_idx"),
            models.Index(
                fields=["status"],
                name="ticket_active_status_idx",
                condition=models.Q(archived_at__isnull=True),
            ),
        ]

    def __str__(self):
        return f"#{self.pk} {self.subject}"


class TicketCollaborator(models.Model):
    pk = models.CompositePrimaryKey("ticket", "user")
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="collaborators",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ticket_collaborations",
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="collaborators_added",
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "ticket"], name="collaborator_user_ticket_idx"),
        ]

    def __str__(self):
        return f"{self.user_id} on ticket {self.ticket_id}"


class SlaCycle(models.Model):
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="sla_cycles",
    )
    cycle_number = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    target_seconds = models.PositiveIntegerField()
    final_elapsed_seconds = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "cycle_number"],
                name="unique_sla_cycle_number",
            )
        ]

    def __str__(self):
        return f"Ticket {self.ticket_id} cycle {self.cycle_number}"


class SlaAcknowledgement(models.Model):
    cycle = models.OneToOneField(
        SlaCycle,
        on_delete=models.CASCADE,
        related_name="acknowledgement",
    )
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sla_acknowledgements",
    )
    acknowledged_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Acknowledgement for {self.cycle}"


class Reply(models.Model):
    class Visibility(models.TextChoices):
        INTERNAL = "internal", "Internal note"
        CUSTOMER_VISIBLE = "customer_visible", "Customer-visible reply"

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="replies",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ticket_replies",
    )
    body = models.TextField()
    visibility = models.CharField(max_length=20, choices=Visibility.choices)
    from_customer = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(visibility__in=["internal", "customer_visible"]),
                name="reply_visibility_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(body__regex=r"\S"),
                name="reply_body_not_blank",
            ),
            models.CheckConstraint(
                condition=models.Q(from_customer=False)
                | models.Q(visibility="customer_visible"),
                name="customer_reply_visible",
            ),
        ]
        indexes = [
            models.Index(fields=["ticket", "created_at"], name="reply_ticket_created_idx"),
        ]

    def __str__(self):
        return f"Reply {self.pk} on ticket {self.ticket_id}"


class TicketEvent(models.Model):
    class EventType(models.TextChoices):
        STATUS_CHANGE = "status_change", "Status change"
        REASSIGNMENT = "reassignment", "Reassignment"
        REPLY_ADDED = "reply_added", "Reply added"
        ARCHIVE = "archive", "Archived"
        RESTORE = "restore", "Restored"
        FIELD_CHANGE = "field_change", "Field change"

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="events",
    )
    event_type = models.CharField(max_length=30, choices=EventType.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ticket_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    old_status = models.CharField(
        max_length=20,
        choices=Ticket.Status.choices,
        null=True,
        blank=True,
    )
    new_status = models.CharField(
        max_length=20,
        choices=Ticket.Status.choices,
        null=True,
        blank=True,
    )
    old_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ticket_events_old_assignee",
    )
    new_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ticket_events_new_assignee",
    )
    reply = models.OneToOneField(
        Reply,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="history_event",
    )
    field_name = models.CharField(max_length=50, null=True, blank=True)
    old_value = models.TextField(null=True, blank=True)
    new_value = models.TextField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    event_type__in=[
                        "status_change",
                        "reassignment",
                        "reply_added",
                        "archive",
                        "restore",
                        "field_change",
                    ]
                ),
                name="ticket_event_type_valid",
            )
        ]
        indexes = [
            models.Index(fields=["ticket", "created_at"], name="event_ticket_created_idx"),
        ]

    def __str__(self):
        return f"{self.get_event_type_display()} on ticket {self.ticket_id}"
