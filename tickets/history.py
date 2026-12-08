"""Append-only ticket history helpers shared by workflow operations."""

from tickets.models import TicketEvent


def record_event(ticket, actor, event_type, **details):
    return TicketEvent.objects.create(
        ticket=ticket,
        actor=actor,
        event_type=event_type,
        **details,
    )


def ticket_timeline(ticket):
    return (
        TicketEvent.objects.filter(ticket=ticket)
        .select_related(
            "actor",
            "old_assignee",
            "new_assignee",
            "reply",
            "reply__author",
        )
        .order_by("created_at", "pk")
    )
