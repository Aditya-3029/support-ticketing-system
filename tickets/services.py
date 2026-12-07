from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from tickets.constants import SLA_TARGET_SECONDS
from tickets.models import SlaCycle, Ticket


def create_ticket(
    *,
    actor,
    subject,
    description,
    requester_name,
    requester_email,
    priority,
    category,
    assignee=None,
):
    """Create a New ticket and its first running SLA cycle.

    An agent becomes the assignee. A submitted assignee is ignored for agents,
    because choosing someone else would be a reassignment. A supervisor may
    leave the ticket unassigned or assign any active user.
    """

    if priority not in SLA_TARGET_SECONDS:
        raise ValidationError("Choose a valid priority.")

    if actor.role == User.Role.AGENT:
        assignee = actor
    elif assignee is not None and not assignee.is_active:
        raise ValidationError("Choose an active user to assign this ticket to.")

    now = timezone.now()
    target_seconds = SLA_TARGET_SECONDS[priority]

    with transaction.atomic():
        ticket = Ticket.objects.create(
            subject=subject,
            description=description,
            requester_name=requester_name,
            requester_email=requester_email,
            priority=priority,
            category=category,
            status=Ticket.Status.NEW,
            assignee=assignee,
            created_by=actor,
            sla_cycle_number=1,
            sla_target_seconds=target_seconds,
            sla_elapsed_seconds=0,
            sla_running_since=now,
        )
        # The cycle points at the ticket, and the ticket points at the cycle,
        # so the link is written after both rows exist.
        cycle = SlaCycle.objects.create(
            ticket=ticket,
            cycle_number=1,
            started_at=now,
            target_seconds=target_seconds,
        )
        ticket.sla_cycle = cycle
        ticket.save(update_fields=["sla_cycle", "updated_at"])
    return ticket
