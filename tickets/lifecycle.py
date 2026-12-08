"""The approved ticket state machine and current-cycle clock operations."""

from django.conf import settings

from accounts.models import User
from tickets.models import Ticket


LEGAL_TRANSITIONS = {
    Ticket.Status.NEW: {Ticket.Status.OPEN},
    Ticket.Status.OPEN: {Ticket.Status.PENDING, Ticket.Status.RESOLVED},
    Ticket.Status.PENDING: {Ticket.Status.OPEN, Ticket.Status.RESOLVED},
    Ticket.Status.RESOLVED: {Ticket.Status.OPEN, Ticket.Status.CLOSED},
    Ticket.Status.CLOSED: {Ticket.Status.OPEN},
}


def transition_options(ticket, user):
    """Return status choices visible in the detail page's action area."""

    targets = LEGAL_TRANSITIONS.get(ticket.status, set())
    if user.role != User.Role.SUPERVISOR:
        targets = targets - {Ticket.Status.CLOSED}
    return [
        (status, Ticket.Status(status).label)
        for status in Ticket.Status.values
        if status in targets
    ]


def reopen_deadline(ticket):
    if ticket.closed_at is None:
        return None
    return ticket.closed_at + settings.TICKET_REOPEN_WINDOW


def pause_clock(ticket, now):
    """Bank active seconds and clear the running marker, if running."""

    if ticket.sla_running_since is None:
        return
    elapsed = int((now - ticket.sla_running_since).total_seconds())
    ticket.sla_elapsed_seconds += max(0, elapsed)
    ticket.sla_running_since = None


def resume_clock(ticket, now, cycle):
    """Run only an active New/Open cycle on a non-archived ticket."""

    if (
        ticket.status in {Ticket.Status.NEW, Ticket.Status.OPEN}
        and ticket.archived_at is None
        and cycle is not None
        and cycle.ended_at is None
        and ticket.sla_running_since is None
    ):
        ticket.sla_running_since = now


def finish_cycle(ticket, cycle, now):
    if cycle is None:
        return
    if cycle.ended_at is None:
        cycle.ended_at = now
        cycle.final_elapsed_seconds = ticket.sla_elapsed_seconds
        cycle.save(update_fields=["ended_at", "final_elapsed_seconds"])


def reactivate_cycle(cycle):
    if cycle is not None and cycle.ended_at is not None:
        cycle.ended_at = None
        cycle.final_elapsed_seconds = None
        cycle.save(update_fields=["ended_at", "final_elapsed_seconds"])
