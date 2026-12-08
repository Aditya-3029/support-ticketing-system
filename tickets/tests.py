from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from tickets.constants import SLA_TARGET_SECONDS
from tickets.models import SlaCycle, Ticket, TicketCollaborator
from tickets.services import create_ticket


class QueueAccessTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent_one = _user("one@example.com", User.Role.AGENT, "Agent One")
        self.agent_two = _user("two@example.com", User.Role.AGENT, "Agent Two")
        self.own = _create(self.agent_one, "Own ticket")
        self.other = _create(self.agent_two, "Other ticket")
        self.unassigned = _create(self.supervisor, "Unassigned ticket", assignee=None)
        self.shared = _create(self.supervisor, "Shared ticket", assignee=self.agent_two)
        TicketCollaborator.objects.create(
            ticket=self.shared,
            user=self.agent_one,
            added_by=self.supervisor,
        )
        self.archived = _create(self.agent_one, "Archived ticket")
        self.archived.archived_at = timezone.now()
        self.archived.save(update_fields=["archived_at", "updated_at"])

    def test_agent_sees_only_assigned_and_collaborating_tickets(self):
        self.client.force_login(self.agent_one)
        response = self.client.get(reverse("ticket-list"))
        self.assertEqual(response.status_code, 200)
        subjects = _subjects(response)
        self.assertEqual(subjects, ["Shared ticket", "Own ticket"])
        self.assertNotContains(response, "Other ticket")
        self.assertNotContains(response, "Unassigned ticket")
        self.assertNotContains(response, "Archived ticket")

    def test_supervisor_sees_every_unarchived_ticket(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"))
        subjects = _subjects(response)
        self.assertEqual(
            subjects,
            ["Shared ticket", "Unassigned ticket", "Other ticket", "Own ticket"],
        )
        self.assertNotIn("Archived ticket", subjects)

    def test_agent_cannot_open_someone_elses_ticket(self):
        self.client.force_login(self.agent_one)
        response = self.client.get(reverse("ticket-detail", args=[self.other.pk]))
        self.assertEqual(response.status_code, 404)

    def test_agent_can_open_own_and_collaborating_tickets(self):
        self.client.force_login(self.agent_one)
        own = self.client.get(reverse("ticket-detail", args=[self.own.pk]))
        shared = self.client.get(reverse("ticket-detail", args=[self.shared.pk]))
        self.assertEqual(own.status_code, 200)
        self.assertEqual(shared.status_code, 200)
        self.assertContains(shared, "Agent One")

    def test_supervisor_can_open_an_unassigned_ticket(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-detail", args=[self.unassigned.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unassigned")

    def test_missing_ticket_is_not_found(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-detail", args=[999999]))
        self.assertEqual(response.status_code, 404)


class TicketCreateTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("agent@example.com", User.Role.AGENT, "Agent")
        self.other = _user("other@example.com", User.Role.AGENT, "Other")

    def test_agent_create_assigns_the_creator(self):
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket-create"), _payload())
        ticket = Ticket.objects.get(subject="Printer jam")
        self.assertRedirects(response, reverse("ticket-detail", args=[ticket.pk]))
        self.assertEqual(ticket.assignee, self.agent)
        self.assertEqual(ticket.created_by, self.agent)
        self.assertEqual(ticket.status, Ticket.Status.NEW)
        self.assertEqual(ticket.sla_target_seconds, SLA_TARGET_SECONDS["high"])
        self.assertEqual(ticket.sla_elapsed_seconds, 0)
        self.assertIsNotNone(ticket.sla_running_since)
        cycle = SlaCycle.objects.get(ticket=ticket)
        self.assertEqual(cycle.cycle_number, 1)
        self.assertEqual(ticket.sla_cycle, cycle)
        self.assertIsNone(cycle.ended_at)

    def test_agent_cannot_assign_the_new_ticket_to_someone_else(self):
        self.client.force_login(self.agent)
        self.client.post(reverse("ticket-create"), _payload(assignee=self.other.pk))
        ticket = Ticket.objects.get(subject="Printer jam")
        self.assertEqual(ticket.assignee, self.agent)

    def test_service_ignores_an_assignee_submitted_for_an_agent(self):
        ticket = create_ticket(
            actor=self.agent,
            assignee=self.other,
            **_fields(),
        )
        self.assertEqual(ticket.assignee, self.agent)

    def test_supervisor_can_leave_a_ticket_unassigned(self):
        self.client.force_login(self.supervisor)
        self.client.post(reverse("ticket-create"), _payload())
        ticket = Ticket.objects.get(subject="Printer jam")
        self.assertIsNone(ticket.assignee)
        self.assertEqual(ticket.created_by, self.supervisor)

    def test_supervisor_can_assign_a_ticket_at_creation(self):
        self.client.force_login(self.supervisor)
        self.client.post(reverse("ticket-create"), _payload(assignee=self.agent.pk))
        ticket = Ticket.objects.get(subject="Printer jam")
        self.assertEqual(ticket.assignee, self.agent)

    def test_supervisor_cannot_assign_an_inactive_user(self):
        self.agent.is_active = False
        self.agent.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            create_ticket(actor=self.supervisor, assignee=self.agent, **_fields())

    def test_blank_subject_is_rejected(self):
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket-create"), _payload(subject="   "))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertContains(response, "Enter a subject.")


class SeedCommandTests(TestCase):
    def test_seed_creates_demo_data_and_is_idempotent(self):
        call_command("seed", stdout=StringIO())

        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(User.objects.filter(role=User.Role.SUPERVISOR).count(), 1)
        self.assertEqual(User.objects.filter(role=User.Role.AGENT).count(), 2)
        self.assertEqual(Ticket.objects.count(), 5)
        self.assertEqual(TicketCollaborator.objects.count(), 1)
        archived = Ticket.objects.get(subject="Old keyboard request")
        self.assertIsNotNone(archived.archived_at)

        call_command("seed", stdout=StringIO())

        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(Ticket.objects.count(), 5)
        self.assertEqual(TicketCollaborator.objects.count(), 1)


def _user(email, role, full_name):
    return User.objects.create_user(
        email=email,
        password="test-pass-123",
        full_name=full_name,
        role=role,
    )


def _fields():
    return {
        "subject": "Printer jam",
        "description": "The printer on floor 3 is jammed.",
        "requester_name": "Office requester",
        "requester_email": "requester@example.com",
        "priority": "high",
        "category": "bug",
    }


def _payload(**overrides):
    payload = _fields()
    payload.update(overrides)
    return payload


def _create(actor, subject, assignee=None):
    kwargs = _fields()
    kwargs["subject"] = subject
    if actor.role == User.Role.SUPERVISOR:
        kwargs["assignee"] = assignee
    return create_ticket(actor=actor, **kwargs)


def _subjects(response):
    return [ticket.subject for ticket in response.context["tickets"]]
