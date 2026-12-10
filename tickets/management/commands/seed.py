from datetime import timedelta
from unittest.mock import patch

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from tickets.constants import SLA_TARGET_SECONDS
from tickets.models import Reply, Ticket
from tickets.services import (
    acknowledge_sla_alert,
    add_collaborator,
    add_reply,
    archive_ticket,
    create_ticket,
    edit_ticket,
    reassign_ticket,
    restore_ticket,
    transition_ticket,
)


DEMO_PASSWORD = "demo-pass-123"

DEMO_USERS = (
    {
        "email": "supervisor@example.com",
        "full_name": "Supervisor",
        "role": User.Role.SUPERVISOR,
    },
    {
        "email": "agent.one@example.com",
        "full_name": "Agent One",
        "role": User.Role.AGENT,
    },
    {
        "email": "agent.two@example.com",
        "full_name": "Agent Two",
        "role": User.Role.AGENT,
    },
)

DEMO_TICKETS = (
    {"key": "warning-unacknowledged", "subject": "VPN client warns before SLA breach", "priority": "urgent", "category": "bug", "assignee": "agent.one@example.com", "age": "warning"},
    {"key": "breach-unacknowledged", "subject": "Invoice correction is overdue", "priority": "high", "category": "billing", "assignee": "agent.two@example.com", "age": "breach", "scenario": "open"},
    {"key": "pending-customer", "subject": "Need customer confirmation", "priority": "normal", "category": "how_to", "assignee": "agent.one@example.com", "scenario": "pending"},
    {"key": "resolved-with-history", "subject": "Printer issue resolved", "priority": "high", "category": "bug", "assignee": "agent.two@example.com", "scenario": "resolved"},
    {"key": "closed-ticket", "subject": "Duplicate invoice closed", "priority": "normal", "category": "billing", "assignee": None, "scenario": "closed"},
    {"key": "reopened-new-cycle", "subject": "Account access reopened", "priority": "urgent", "category": "other", "assignee": "agent.one@example.com", "age": "breach", "scenario": "reopened"},
    {"key": "inbound-reply-reopened", "subject": "Customer replied to pending request", "priority": "normal", "category": "how_to", "assignee": "agent.two@example.com", "scenario": "inbound"},
    {"key": "archived-paused", "subject": "Archived keyboard request", "priority": "low", "category": "other", "assignee": "agent.one@example.com", "scenario": "archived"},
    {"key": "restored-ticket", "subject": "Restored network request", "priority": "high", "category": "bug", "assignee": "agent.one@example.com", "scenario": "restored"},
    {"key": "collaborative-ticket", "subject": "Shared inbox badge issue", "priority": "low", "category": "bug", "assignee": "agent.two@example.com", "scenario": "collaborative"},
    {"key": "reassigned-ticket", "subject": "Reassigned account question", "priority": "normal", "category": "other", "assignee": "agent.one@example.com", "scenario": "reassigned"},
    {"key": "warning-acknowledged", "subject": "Acknowledged SLA warning", "priority": "low", "category": "billing", "assignee": "agent.two@example.com", "age": "warning", "scenario": "acknowledged"},
)


class Command(BaseCommand):
    help = "Create safe, repeatable demo accounts and tickets for the support queue."

    def handle(self, *args, **options):
        messages = []
        with transaction.atomic():
            existing_users = _validate_demo_users()
            users = {}
            for spec in DEMO_USERS:
                user, created = _upsert_user(
                    spec,
                    existing_users.get(spec["email"].casefold()),
                )
                users[spec["email"]] = user
                if created:
                    messages.append(
                        f"Created {spec['email']} with demo password {DEMO_PASSWORD}."
                    )
                else:
                    messages.append(f"Reused {spec['email']} unchanged; its password was not reset.")

            supervisor = users["supervisor@example.com"]
            agent_one = users["agent.one@example.com"]
            agent_two = users["agent.two@example.com"]

            tickets = {}
            for spec in DEMO_TICKETS:
                assignee = users[spec["assignee"]] if spec["assignee"] else None
                ticket, created = _seed_ticket(spec, supervisor, assignee)
                tickets[spec["key"]] = ticket
                if created:
                    _populate_ticket(spec, ticket, supervisor, agent_one, agent_two)

        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
        for message in messages:
            self.stdout.write(message)
        self.stdout.write(f"Created or reused {len(tickets)} seed-owned tickets.")
        self.stdout.write("Existing demo accounts and seed-owned tickets were preserved on reruns.")


def _validate_demo_users():
    emails = [spec["email"] for spec in DEMO_USERS]
    existing = {
        user.email.casefold(): user
        for user in User.objects.select_for_update().filter(email__in=emails)
    }
    conflicts = []
    for spec in DEMO_USERS:
        user = existing.get(spec["email"].casefold())
        if user is None:
            continue
        if not user.is_active:
            conflicts.append(f"{spec['email']} is inactive")
        if user.role != spec["role"]:
            conflicts.append(
                f"{spec['email']} has role {user.role!r}; expected {spec['role']}"
            )
    if conflicts:
        raise CommandError("Demo account conflict; no seed data was changed: " + "; ".join(conflicts))
    return existing


def _upsert_user(spec, existing=None):
    """Create a missing demo account; return existing accounts without mutation."""

    if existing is not None:
        return existing, False
    user = User.objects.create_user(
        email=spec["email"],
        password=DEMO_PASSWORD,
        full_name=spec["full_name"],
        role=spec["role"],
        is_active=True,
    )
    return user, True


def _seed_ticket(spec, actor, assignee):
    existing = Ticket.objects.filter(seed_key=spec["key"]).first()
    if existing is not None:
        return existing, False

    created_at = None
    if spec.get("age"):
        now = timezone.now()
        target = timedelta(seconds=SLA_TARGET_SECONDS[spec["priority"]])
        age = target - timedelta(minutes=30) if spec["age"] == "warning" else target + timedelta(minutes=30)
        created_at = now - age

    if created_at is None:
        ticket = _create_ticket(spec, actor, assignee)
    else:
        # Seed through create_ticket while fixing only its clock input, so SLA
        # fields and the first cycle are still initialized by the domain service.
        with patch("tickets.services.timezone.now", return_value=created_at):
            ticket = _create_ticket(spec, actor, assignee)
    ticket.seed_key = spec["key"]
    ticket.save(update_fields=["seed_key"])
    return ticket, True


def _create_ticket(spec, actor, assignee):
    return create_ticket(
        actor=actor,
        subject=spec["subject"],
        description=f"Demo scenario: {spec['subject']}",
        requester_name="Demo requester",
        requester_email="requester@example.com",
        priority=spec["priority"],
        category=spec["category"],
        assignee=assignee,
    )


def _populate_ticket(spec, ticket, supervisor, agent_one, agent_two):
    scenario = spec.get("scenario")
    actor = ticket.assignee or supervisor

    if scenario == "open":
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
    elif scenario == "pending":
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.PENDING)
    elif scenario == "resolved":
        add_reply(
            actor=actor,
            ticket_id=ticket.pk,
            body="I am checking the printer configuration.",
            visibility=Reply.Visibility.INTERNAL,
        )
        add_reply(
            actor=actor,
            ticket_id=ticket.pk,
            body="The printer is working again. Please try another test page.",
            visibility=Reply.Visibility.CUSTOMER_VISIBLE,
        )
        edit_ticket(
            actor=actor,
            ticket_id=ticket.pk,
            values={"requester_name": "Facilities team"},
        )
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
    elif scenario == "closed":
        transition_ticket(actor=supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
        transition_ticket(actor=supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.CLOSED)
    elif scenario == "reopened":
        acknowledge_sla_alert(actor=supervisor, ticket_id=ticket.pk)
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
        transition_ticket(actor=supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.CLOSED)
        transition_ticket(actor=supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
    elif scenario == "inbound":
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=actor, ticket_id=ticket.pk, to_status=Ticket.Status.PENDING)
        add_reply(
            actor=actor,
            ticket_id=ticket.pk,
            body="I have restarted the router; the connection is stable now.",
            visibility=Reply.Visibility.CUSTOMER_VISIBLE,
            from_customer=True,
        )
    elif scenario == "archived":
        archive_ticket(actor=supervisor, ticket_id=ticket.pk)
    elif scenario == "restored":
        archive_ticket(actor=supervisor, ticket_id=ticket.pk)
        restore_ticket(actor=supervisor, ticket_id=ticket.pk)
    elif scenario == "collaborative":
        add_collaborator(
            actor=supervisor,
            ticket_id=ticket.pk,
            collaborator_id=agent_one.pk,
        )
    elif scenario == "reassigned":
        reassign_ticket(
            actor=supervisor,
            ticket_id=ticket.pk,
            new_assignee_id=agent_two.pk,
        )
    elif scenario == "acknowledged":
        acknowledge_sla_alert(actor=supervisor, ticket_id=ticket.pk)
