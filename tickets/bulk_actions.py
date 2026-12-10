"""Supervisor-only ticket batch actions with an independent transaction per row."""

import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.http import Http404

from accounts.models import User
from tickets.models import Ticket
from tickets.permissions import visible_tickets
from tickets.services import reassign_ticket, transition_ticket


_TICKET_ID = re.compile(r"^[0-9]+$")
MAX_BULK_SELECTIONS = 25
MAX_TICKET_ID = (2**63) - 1


def process_bulk_action(
    *,
    actor,
    selected_ids,
    action,
    new_assignee_id=None,
    request_error=None,
):
    """Apply an action independently and return one result for each submitted ID."""

    if (
        not actor.is_authenticated
        or not actor.is_active
        or actor.role != User.Role.SUPERVISOR
    ):
        raise PermissionDenied("Only supervisors can perform bulk ticket actions.")

    results = []
    if len(selected_ids) > MAX_BULK_SELECTIONS:
        for raw_id in selected_ids:
            identifier = str(raw_id)
            results.append(
                _result(
                    identifier,
                    None,
                    False,
                    f"Select no more than {MAX_BULK_SELECTIONS} tickets from one queue page.",
                )
            )
        return results

    seen_ids = set()
    for raw_id in selected_ids:
        identifier = str(raw_id)
        ticket_id = _parse_ticket_id(identifier)
        if ticket_id is None:
            results.append(_result(identifier, None, False, "Invalid ticket identifier."))
            continue

        if ticket_id in seen_ids:
            ticket = _visible_ticket(actor, ticket_id)
            results.append(
                _result(
                    identifier,
                    ticket.subject if ticket else None,
                    False,
                    "This ticket was selected more than once; it was processed only once.",
                )
            )
            continue
        seen_ids.add(ticket_id)

        if request_error:
            ticket = _visible_ticket(actor, ticket_id)
            results.append(
                _result(identifier, ticket.subject if ticket else None, False, request_error)
            )
            continue

        if action not in {"reassign", "close"}:
            ticket = _visible_ticket(actor, ticket_id)
            results.append(
                _result(identifier, ticket.subject if ticket else None, False, "Choose a valid bulk action.")
            )
            continue

        subject = None
        try:
            with transaction.atomic():
                # This uses the default queue scope, so archived/stale IDs cannot
                # be acted on. The lock closes the gap between checking and acting.
                ticket = visible_tickets(actor).select_for_update(of=("self",)).get(pk=ticket_id)
                subject = ticket.subject
                if action == "reassign":
                    reassign_ticket(
                        actor=actor,
                        ticket_id=ticket_id,
                        new_assignee_id=new_assignee_id,
                    )
                else:
                    transition_ticket(
                        actor=actor,
                        ticket_id=ticket_id,
                        to_status=Ticket.Status.CLOSED,
                    )
        except Ticket.DoesNotExist:
            results.append(
                _result(identifier, None, False, "Ticket is archived or unavailable in the active queue.")
            )
        except Http404:
            results.append(
                _result(identifier, None, False, "Ticket is archived or unavailable in the active queue.")
            )
        except ValidationError as exc:
            results.append(_result(identifier, subject, False, _error_text(exc)))
        except PermissionDenied as exc:
            results.append(_result(identifier, subject, False, str(exc)))
        except DatabaseError:
            results.append(
                _result(
                    identifier,
                    subject,
                    False,
                    "A database constraint prevented this action; no changes were saved.",
                )
            )
        else:
            results.append(_result(identifier, subject, True, "Action completed successfully."))

    return results


def _parse_ticket_id(identifier):
    if not _TICKET_ID.fullmatch(identifier):
        return None
    try:
        value = int(identifier)
    except ValueError:
        return None
    return value if 0 < value <= MAX_TICKET_ID else None


def _visible_ticket(actor, ticket_id):
    return visible_tickets(actor).filter(pk=ticket_id).first()


def _result(identifier, subject, success, message):
    return {
        "identifier": identifier,
        "subject": subject,
        "success": success,
        "message": message,
    }


def _error_text(error):
    if hasattr(error, "messages"):
        return "; ".join(error.messages)
    return str(error)
