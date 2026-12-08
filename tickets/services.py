"""Transactional ticket commands used by views and the seed command."""

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from accounts.models import User
from tickets.constants import SLA_TARGET_SECONDS
from tickets.history import record_event
from tickets.lifecycle import (
    LEGAL_TRANSITIONS,
    finish_cycle,
    pause_clock,
    reactivate_cycle,
    resume_clock,
)
from tickets.models import (
    Reply,
    SlaAcknowledgement,
    SlaCycle,
    Ticket,
    TicketCollaborator,
    TicketEvent,
)
from tickets.permissions import can_act_on_ticket
from tickets.sla_alerts import alert_state, elapsed_seconds


EDITABLE_FIELDS = (
    "subject",
    "description",
    "requester_name",
    "requester_email",
    "priority",
    "category",
)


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
        cycle = SlaCycle.objects.create(
            ticket=ticket,
            cycle_number=1,
            started_at=now,
            target_seconds=target_seconds,
        )
        ticket.sla_cycle = cycle
        ticket.save(update_fields=["sla_cycle", "updated_at"])
    return ticket


def edit_ticket(*, actor, ticket_id, values):
    unknown_fields = set(values) - set(EDITABLE_FIELDS)
    if unknown_fields:
        raise ValidationError("Ticket assignment and status cannot be changed in the edit form.")

    with transaction.atomic():
        ticket, cycle = _lock_action_ticket(actor, ticket_id)
        changes = {}
        for field_name in EDITABLE_FIELDS:
            if field_name not in values:
                continue
            new_value = values[field_name]
            old_value = getattr(ticket, field_name)
            if old_value != new_value:
                changes[field_name] = (old_value, new_value)

        if not changes:
            return ticket

        if "priority" in changes:
            priority = changes["priority"][1]
            if priority not in SLA_TARGET_SECONDS:
                raise ValidationError("Choose a valid priority.")
            target_seconds = SLA_TARGET_SECONDS[priority]
            ticket.sla_target_seconds = target_seconds
            if cycle is not None and cycle.ended_at is None:
                cycle.target_seconds = target_seconds
                cycle.save(update_fields=["target_seconds"])

        for field_name, (_, new_value) in changes.items():
            setattr(ticket, field_name, new_value)
        ticket.save()

        for field_name, (old_value, new_value) in changes.items():
            record_event(
                ticket,
                actor,
                TicketEvent.EventType.FIELD_CHANGE,
                field_name=field_name,
                old_value=str(old_value),
                new_value=str(new_value),
            )
    return ticket


def add_reply(*, actor, ticket_id, body, visibility, from_customer=False):
    cleaned_body = body.strip()
    if not cleaned_body:
        raise ValidationError("Enter a reply message.")
    if visibility not in Reply.Visibility.values:
        raise ValidationError("Choose a valid reply visibility.")
    if from_customer and visibility != Reply.Visibility.CUSTOMER_VISIBLE:
        raise ValidationError("An inbound customer reply must be customer-visible.")

    with transaction.atomic():
        ticket, cycle = _lock_action_ticket(actor, ticket_id)
        reply = Reply.objects.create(
            ticket=ticket,
            author=actor,
            body=cleaned_body,
            visibility=visibility,
            from_customer=from_customer,
        )
        record_event(
            ticket,
            actor,
            TicketEvent.EventType.REPLY_ADDED,
            reply=reply,
        )

        if from_customer and ticket.status == Ticket.Status.PENDING:
            _transition_locked(actor, ticket, cycle, Ticket.Status.OPEN, timezone.now())
    return reply


def transition_ticket(*, actor, ticket_id, to_status):
    with transaction.atomic():
        ticket, cycle = _lock_action_ticket(actor, ticket_id)
        return _transition_locked(actor, ticket, cycle, to_status, timezone.now())


def _transition_locked(actor, ticket, cycle, to_status, now):
    if to_status not in Ticket.Status.values:
        raise ValidationError("Choose a valid ticket status.")
    if to_status == ticket.status:
        raise ValidationError(f"The ticket is already {ticket.get_status_display()}.")
    if to_status not in LEGAL_TRANSITIONS.get(ticket.status, set()):
        raise ValidationError(
            f"A ticket cannot move from {ticket.get_status_display()} "
            f"to {Ticket.Status(to_status).label}."
        )
    if to_status == Ticket.Status.CLOSED and actor.role != User.Role.SUPERVISOR:
        raise PermissionDenied("Only a supervisor can close a ticket.")

    old_status = ticket.status
    if old_status == Ticket.Status.CLOSED and to_status == Ticket.Status.OPEN:
        deadline = ticket.closed_at + settings.TICKET_REOPEN_WINDOW if ticket.closed_at else None
        if deadline is None or now > deadline:
            window_days = settings.TICKET_REOPEN_WINDOW.days
            raise ValidationError(
                f"This ticket was closed outside the {window_days}-day reopen window and cannot be reopened."
            )

    if to_status == Ticket.Status.PENDING:
        pause_clock(ticket, now)
    elif to_status == Ticket.Status.RESOLVED:
        pause_clock(ticket, now)
        finish_cycle(ticket, cycle, now)
    elif old_status == Ticket.Status.RESOLVED and to_status == Ticket.Status.OPEN:
        if cycle is None:
            raise ValidationError("This ticket has no active SLA cycle to resume.")
        reactivate_cycle(cycle)
    elif old_status == Ticket.Status.CLOSED and to_status == Ticket.Status.OPEN:
        if cycle is None:
            raise ValidationError("This ticket has no prior SLA cycle to reopen.")
        target_seconds = SLA_TARGET_SECONDS[ticket.priority]
        cycle = SlaCycle.objects.create(
            ticket=ticket,
            cycle_number=ticket.sla_cycle_number + 1,
            started_at=now,
            target_seconds=target_seconds,
        )
        ticket.sla_cycle = cycle
        ticket.sla_cycle_number += 1
        ticket.sla_target_seconds = target_seconds
        ticket.sla_elapsed_seconds = 0
        ticket.sla_running_since = None

    ticket.status = to_status
    if to_status == Ticket.Status.CLOSED:
        ticket.closed_at = now
    elif to_status == Ticket.Status.OPEN:
        ticket.closed_at = None
        resume_clock(ticket, now, cycle)
    ticket.save()

    record_event(
        ticket,
        actor,
        TicketEvent.EventType.STATUS_CHANGE,
        old_status=old_status,
        new_status=to_status,
    )
    return ticket


def archive_ticket(*, actor, ticket_id):
    with transaction.atomic():
        ticket, _cycle = _lock_action_ticket(actor, ticket_id)
        if ticket.archived_at is not None:
            raise ValidationError("This ticket is already archived.")
        now = timezone.now()
        pause_clock(ticket, now)
        ticket.archived_at = now
        ticket.save()
        record_event(ticket, actor, TicketEvent.EventType.ARCHIVE)
    return ticket


def restore_ticket(*, actor, ticket_id):
    with transaction.atomic():
        ticket, cycle = _lock_action_ticket(actor, ticket_id)
        if ticket.archived_at is None:
            raise ValidationError("This ticket is not archived.")
        now = timezone.now()
        ticket.archived_at = None
        resume_clock(ticket, now, cycle)
        ticket.save()
        record_event(ticket, actor, TicketEvent.EventType.RESTORE)
    return ticket


def add_collaborator(*, actor, ticket_id, collaborator_id):
    _require_supervisor(actor)
    with transaction.atomic():
        ticket, _cycle = _lock_action_ticket(actor, ticket_id)
        collaborator = _active_agent(collaborator_id)
        if ticket.assignee_id == collaborator.pk:
            raise ValidationError("The primary assignee cannot also be a collaborator.")
        if TicketCollaborator.objects.filter(ticket=ticket, user=collaborator).exists():
            raise ValidationError("This agent is already a collaborator.")
        return TicketCollaborator.objects.create(
            ticket=ticket,
            user=collaborator,
            added_by=actor,
        )


def remove_collaborator(*, actor, ticket_id, collaborator_id):
    _require_supervisor(actor)
    with transaction.atomic():
        ticket, _cycle = _lock_action_ticket(actor, ticket_id)
        collaborator = TicketCollaborator.objects.filter(
            ticket=ticket,
            user_id=collaborator_id,
        ).first()
        if collaborator is None:
            raise ValidationError("This agent is not a collaborator on the ticket.")
        collaborator.delete()


def reassign_ticket(*, actor, ticket_id, new_assignee_id):
    _require_supervisor(actor)
    with transaction.atomic():
        ticket, _cycle = _lock_action_ticket(actor, ticket_id)
        new_assignee = _active_agent(new_assignee_id)
        old_assignee_id = ticket.assignee_id
        if old_assignee_id == new_assignee.pk:
            raise ValidationError("The ticket is already assigned to this agent.")

        # A user can be represented by only one of these two access paths.
        TicketCollaborator.objects.filter(
            ticket=ticket,
            user=new_assignee,
        ).delete()
        ticket.assignee = new_assignee
        ticket.save()
        record_event(
            ticket,
            actor,
            TicketEvent.EventType.REASSIGNMENT,
            old_assignee_id=old_assignee_id,
            new_assignee=new_assignee,
        )
    return ticket


def acknowledge_sla_alert(*, actor, ticket_id):
    """Acknowledge the current qualifying alert once for its SLA cycle."""

    with transaction.atomic():
        ticket, cycle = _lock_action_ticket(actor, ticket_id)
        if cycle is None:
            raise ValidationError("This ticket has no SLA cycle to acknowledge.")

        existing = SlaAcknowledgement.objects.filter(cycle=cycle).first()
        if existing is not None:
            return existing

        if (
            ticket.archived_at is not None
            or ticket.status not in {Ticket.Status.NEW, Ticket.Status.OPEN}
            or cycle.ended_at is not None
        ):
            raise ValidationError("This ticket has no active SLA alert.")

        now = timezone.now()
        if alert_state(elapsed_seconds(ticket, now), ticket.sla_target_seconds) is None:
            raise ValidationError("This ticket has no active SLA alert.")

        return SlaAcknowledgement.objects.create(cycle=cycle, acknowledged_by=actor)


def _require_supervisor(actor):
    if not actor.is_authenticated or not actor.is_active or actor.role != User.Role.SUPERVISOR:
        raise PermissionDenied("Only supervisors can manage collaborators or reassign tickets.")


def _active_agent(user_id):
    user = User.objects.filter(
        pk=user_id,
        role=User.Role.AGENT,
        is_active=True,
    ).first()
    if user is None:
        raise ValidationError("Choose an active agent.")
    return user


def _lock_action_ticket(actor, ticket_id):
    try:
        ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    except Ticket.DoesNotExist as exc:
        raise Http404("Ticket not found.") from exc

    if not can_act_on_ticket(actor, ticket):
        raise Http404("Ticket not found.")

    cycle = None
    if ticket.sla_cycle_id is not None:
        cycle = SlaCycle.objects.select_for_update().get(pk=ticket.sla_cycle_id)
    return ticket, cycle
