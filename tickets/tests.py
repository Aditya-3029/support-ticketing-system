from io import StringIO
from datetime import timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.core.management import call_command
from django.http import Http404
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from tickets.constants import SLA_TARGET_SECONDS
from tickets.models import (
    Reply,
    SlaAcknowledgement,
    SlaCycle,
    Ticket,
    TicketCollaborator,
    TicketEvent,
)
from tickets.dashboard import dashboard_data
from tickets.sla_alerts import active_alerts, alert_state, elapsed_seconds
from tickets.services import (
    acknowledge_sla_alert,
    add_collaborator,
    add_reply,
    archive_ticket,
    create_ticket,
    edit_ticket,
    reassign_ticket,
    remove_collaborator,
    restore_ticket,
    transition_ticket,
)
from tickets.lifecycle import LEGAL_TRANSITIONS
from tickets.history import ticket_timeline
from tickets.forms import TicketQueueFilterForm
from tickets.permissions import can_view_ticket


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

    def test_agent_cannot_edit_or_reply_to_an_unrelated_ticket(self):
        self.client.force_login(self.agent_one)
        edit = self.client.get(reverse("ticket-edit", args=[self.other.pk]))
        reply = self.client.post(reverse("ticket-reply", args=[self.other.pk]), {
            "body": "forged", "visibility": Reply.Visibility.CUSTOMER_VISIBLE,
        })
        self.assertEqual(edit.status_code, 404)
        self.assertEqual(reply.status_code, 404)
        self.assertFalse(Reply.objects.filter(ticket=self.other).exists())

    def test_existing_detail_route_renders_timeline_and_actions(self):
        self.client.force_login(self.agent_one)
        response = self.client.get(reverse("ticket-detail", args=[self.own.pk]))
        self.assertContains(response, "Timeline")
        self.assertContains(response, "Add reply or internal note")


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


class TicketLifecycleTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("agent@example.com", User.Role.AGENT, "Agent")

    def test_every_status_pair_obeys_the_transition_allow_list(self):
        for source in Ticket.Status.values:
            for target in Ticket.Status.values:
                with self.subTest(source=source, target=target):
                    ticket = _create(self.supervisor, f"{source} to {target}", assignee=self.agent)
                    ticket.status = source
                    if source == Ticket.Status.CLOSED:
                        ticket.closed_at = timezone.now() - timedelta(hours=1)
                    ticket.save(update_fields=["status", "closed_at"])
                    if target in LEGAL_TRANSITIONS[source]:
                        transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=target)
                        ticket.refresh_from_db()
                        self.assertEqual(ticket.status, target)
                    else:
                        with self.assertRaises(ValidationError):
                            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=target)
                        ticket.refresh_from_db()
                        self.assertEqual(ticket.status, source)

    def test_agent_cannot_close_even_when_transition_is_legal(self):
        ticket = _create(self.agent, "Resolved ticket")
        ticket.status = Ticket.Status.RESOLVED
        ticket.save(update_fields=["status"])
        with self.assertRaises(PermissionDenied):
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.CLOSED)

    def test_closed_ticket_reopens_at_window_boundary_and_starts_fresh_cycle(self):
        ticket = _create(self.supervisor, "Closed ticket", assignee=self.agent)
        ticket.status = Ticket.Status.CLOSED
        ticket.closed_at = timezone.now() - timedelta(days=7)
        ticket.sla_running_since = None
        ticket.save(update_fields=["status", "closed_at", "sla_running_since"])
        before = ticket.sla_cycle_number
        with patch("tickets.services.timezone.now", return_value=ticket.closed_at + timedelta(days=7)):
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        self.assertEqual(ticket.sla_cycle_number, before + 1)
        self.assertEqual(ticket.sla_elapsed_seconds, 0)
        self.assertIsNotNone(ticket.sla_running_since)

    def test_closed_ticket_cannot_reopen_after_window(self):
        ticket = _create(self.supervisor, "Expired closed ticket")
        ticket.status = Ticket.Status.CLOSED
        ticket.closed_at = timezone.now() - timedelta(days=7, seconds=1)
        ticket.save(update_fields=["status", "closed_at"])
        with self.assertRaisesMessage(ValidationError, "outside the 7-day reopen window"):
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)

    def test_pending_pauses_then_open_resumes_clock(self):
        ticket = _create(self.agent, "Clock ticket")
        ticket.sla_running_since = timezone.now() - timedelta(seconds=11)
        ticket.save(update_fields=["sla_running_since"])
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.PENDING)
        ticket.refresh_from_db()
        self.assertGreaterEqual(ticket.sla_elapsed_seconds, 11)
        self.assertIsNone(ticket.sla_running_since)
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.sla_running_since)

    def test_resolved_reopen_reuses_cycle_and_resume(self):
        ticket = _create(self.agent, "Resolved cycle")
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
        cycle_id = ticket.sla_cycle_id
        transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        cycle = SlaCycle.objects.get(pk=cycle_id)
        self.assertEqual(ticket.sla_cycle_id, cycle_id)
        self.assertIsNone(cycle.ended_at)
        self.assertIsNotNone(ticket.sla_running_since)


class TicketMutationTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("agent@example.com", User.Role.AGENT, "Agent")
        self.ticket = _create(self.agent, "Action ticket")

    def test_agent_edits_allowed_fields_and_records_each_change(self):
        edit_ticket(actor=self.agent, ticket_id=self.ticket.pk, values={"subject": "Updated subject"})
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.subject, "Updated subject")
        event = TicketEvent.objects.get(ticket=self.ticket, event_type=TicketEvent.EventType.FIELD_CHANGE)
        self.assertEqual((event.field_name, event.old_value, event.new_value), ("subject", "Action ticket", "Updated subject"))

    def test_assignment_and_status_are_not_editable(self):
        with self.assertRaises(ValidationError):
            edit_ticket(actor=self.agent, ticket_id=self.ticket.pk, values={"assignee": self.supervisor})

    def test_priority_edit_updates_target_without_resetting_elapsed(self):
        self.ticket.sla_elapsed_seconds = 37
        self.ticket.save(update_fields=["sla_elapsed_seconds"])
        edit_ticket(actor=self.agent, ticket_id=self.ticket.pk, values={"priority": Ticket.Priority.URGENT})
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.sla_elapsed_seconds, 37)
        self.assertEqual(self.ticket.sla_target_seconds, SLA_TARGET_SECONDS[Ticket.Priority.URGENT])

    def test_inbound_reply_must_be_customer_visible(self):
        with self.assertRaisesMessage(ValidationError, "must be customer-visible"):
            add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Reply", visibility=Reply.Visibility.INTERNAL, from_customer=True)

    def test_internal_and_customer_visible_replies_are_recorded(self):
        internal = add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Private note", visibility=Reply.Visibility.INTERNAL)
        public = add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Sent response", visibility=Reply.Visibility.CUSTOMER_VISIBLE)
        self.assertEqual(internal.visibility, Reply.Visibility.INTERNAL)
        self.assertFalse(internal.from_customer)
        self.assertEqual(public.visibility, Reply.Visibility.CUSTOMER_VISIBLE)
        self.assertEqual(TicketEvent.objects.filter(event_type=TicketEvent.EventType.REPLY_ADDED).count(), 2)

    def test_inbound_customer_reply_reopens_pending_ticket_atomically(self):
        transition_ticket(actor=self.agent, ticket_id=self.ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=self.agent, ticket_id=self.ticket.pk, to_status=Ticket.Status.PENDING)
        reply = add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Customer answered", visibility=Reply.Visibility.CUSTOMER_VISIBLE, from_customer=True)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.OPEN)
        self.assertIsNotNone(self.ticket.sla_running_since)
        self.assertTrue(TicketEvent.objects.filter(reply=reply, event_type=TicketEvent.EventType.REPLY_ADDED).exists())
        self.assertTrue(TicketEvent.objects.filter(event_type=TicketEvent.EventType.STATUS_CHANGE, old_status=Ticket.Status.PENDING, new_status=Ticket.Status.OPEN).exists())

    def test_archive_pauses_and_restore_resumes_active_clock_with_events(self):
        archive_ticket(actor=self.agent, ticket_id=self.ticket.pk)
        self.ticket.refresh_from_db()
        self.assertIsNotNone(self.ticket.archived_at)
        self.assertIsNone(self.ticket.sla_running_since)
        restore_ticket(actor=self.agent, ticket_id=self.ticket.pk)
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.archived_at)
        self.assertIsNotNone(self.ticket.sla_running_since)
        self.assertEqual(list(TicketEvent.objects.filter(ticket=self.ticket).values_list("event_type", flat=True)), ["archive", "restore"])

    def test_timeline_is_chronological_and_includes_replies(self):
        reply = add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="First", visibility=Reply.Visibility.CUSTOMER_VISIBLE)
        transition_ticket(actor=self.agent, ticket_id=self.ticket.pk, to_status=Ticket.Status.OPEN)
        events = list(ticket_timeline(self.ticket))
        self.assertEqual(events, sorted(events, key=lambda event: (event.created_at, event.pk)))
        self.assertEqual(events[0].reply_id, reply.pk)

    def test_database_rejects_reply_and_event_update_or_delete(self):
        if connection.vendor != "postgresql":
            self.skipTest("Immutability triggers are PostgreSQL-specific")
        reply = add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Immutable", visibility=Reply.Visibility.INTERNAL)
        event = TicketEvent.objects.get(reply=reply)
        for table, pk in (("tickets_reply", reply.pk), ("tickets_ticketevent", event.pk)):
            for operation in ("UPDATE", "DELETE"):
                with self.subTest(table=table, operation=operation):
                    sql = f"UPDATE {table} SET id = id WHERE id = %s" if operation == "UPDATE" else f"DELETE FROM {table} WHERE id = %s"
                    with self.assertRaises(DatabaseError):
                        with transaction.atomic():
                            with connection.cursor() as cursor:
                                cursor.execute(sql, [pk])

    def test_reply_and_audit_event_roll_back_if_automatic_reopen_fails(self):
        transition_ticket(actor=self.agent, ticket_id=self.ticket.pk, to_status=Ticket.Status.OPEN)
        transition_ticket(actor=self.agent, ticket_id=self.ticket.pk, to_status=Ticket.Status.PENDING)
        reply_count = Reply.objects.count()
        event_count = TicketEvent.objects.count()
        with patch("tickets.services._transition_locked", side_effect=ValidationError("forced failure")):
            with self.assertRaises(ValidationError):
                add_reply(actor=self.agent, ticket_id=self.ticket.pk, body="Customer response", visibility=Reply.Visibility.CUSTOMER_VISIBLE, from_customer=True)
        self.assertEqual(Reply.objects.count(), reply_count)
        self.assertEqual(TicketEvent.objects.count(), event_count)

    def test_agent_cannot_close_from_detail_action(self):
        self.ticket.status = Ticket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket-transition", args=[self.ticket.pk]), {"to_status": Ticket.Status.CLOSED})
        self.assertRedirects(response, reverse("ticket-detail", args=[self.ticket.pk]))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.RESOLVED)


class CollaboratorAndReassignmentTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("agent@example.com", User.Role.AGENT, "Agent")
        self.other_agent = _user("other@example.com", User.Role.AGENT, "Other agent")
        self.ticket = _create(self.supervisor, "Assignment ticket", assignee=self.agent)

    def test_supervisor_adds_and_removes_collaborator(self):
        add_collaborator(
            actor=self.supervisor,
            ticket_id=self.ticket.pk,
            collaborator_id=self.other_agent.pk,
        )
        relation = TicketCollaborator.objects.get(ticket=self.ticket, user=self.other_agent)
        self.assertEqual(relation.added_by, self.supervisor)
        remove_collaborator(
            actor=self.supervisor,
            ticket_id=self.ticket.pk,
            collaborator_id=self.other_agent.pk,
        )
        self.assertFalse(TicketCollaborator.objects.filter(ticket=self.ticket).exists())

    def test_duplicate_and_primary_assignee_collaborator_are_rejected(self):
        add_collaborator(
            actor=self.supervisor,
            ticket_id=self.ticket.pk,
            collaborator_id=self.other_agent.pk,
        )
        with self.assertRaisesMessage(ValidationError, "already a collaborator"):
            add_collaborator(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                collaborator_id=self.other_agent.pk,
            )
        with self.assertRaisesMessage(ValidationError, "primary assignee"):
            add_collaborator(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                collaborator_id=self.agent.pk,
            )
        self.assertEqual(TicketCollaborator.objects.filter(ticket=self.ticket).count(), 1)

    def test_remove_does_not_remove_access_when_user_is_still_assignee(self):
        # Simulate a legacy/externally-created overlap to verify the access rule.
        TicketCollaborator.objects.create(
            ticket=self.ticket,
            user=self.agent,
            added_by=self.supervisor,
        )
        remove_collaborator(
            actor=self.supervisor,
            ticket_id=self.ticket.pk,
            collaborator_id=self.agent.pk,
        )
        self.assertTrue(self.ticket.assignee_id == self.agent.pk)
        self.assertTrue(can_view_ticket(self.agent, self.ticket))

    def test_agent_cannot_manage_collaborators_or_reassign_by_forged_posts(self):
        self.client.force_login(self.agent)
        add_response = self.client.post(
            reverse("ticket-collaborator-add", args=[self.ticket.pk]),
            {"collaborator": self.other_agent.pk},
        )
        remove_response = self.client.post(
            reverse("ticket-collaborator-remove", args=[self.ticket.pk, self.other_agent.pk]),
        )
        reassign_response = self.client.post(
            reverse("ticket-reassign", args=[self.ticket.pk]),
            {"assignee": self.other_agent.pk},
        )
        self.assertEqual(add_response.status_code, 403)
        self.assertEqual(remove_response.status_code, 403)
        self.assertEqual(reassign_response.status_code, 403)
        self.assertFalse(TicketCollaborator.objects.filter(ticket=self.ticket).exists())
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee, self.agent)

    def test_management_controls_render_only_for_supervisors(self):
        self.client.force_login(self.supervisor)
        supervisor_page = self.client.get(reverse("ticket-detail", args=[self.ticket.pk]))
        self.assertContains(supervisor_page, "Add active agent as collaborator")
        self.assertContains(supervisor_page, "Reassign to an active agent")
        self.client.force_login(self.agent)
        agent_page = self.client.get(reverse("ticket-detail", args=[self.ticket.pk]))
        self.assertNotContains(agent_page, "Add active agent as collaborator")
        self.assertNotContains(agent_page, "Reassign to an active agent")

    def test_collaborator_cannot_manage_collaborators_even_on_accessible_ticket(self):
        TicketCollaborator.objects.create(
            ticket=self.ticket,
            user=self.other_agent,
            added_by=self.supervisor,
        )
        self.client.force_login(self.other_agent)
        response = self.client.post(
            reverse("ticket-collaborator-remove", args=[self.ticket.pk, self.other_agent.pk]),
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(TicketCollaborator.objects.filter(ticket=self.ticket, user=self.other_agent).exists())

    def test_only_active_agents_can_become_collaborators_or_assignees(self):
        self.other_agent.is_active = False
        self.other_agent.save(update_fields=["is_active"])
        with self.assertRaisesMessage(ValidationError, "active agent"):
            add_collaborator(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                collaborator_id=self.other_agent.pk,
            )
        with self.assertRaisesMessage(ValidationError, "active agent"):
            reassign_ticket(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                new_assignee_id=self.other_agent.pk,
            )
        with self.assertRaises(ValidationError):
            add_collaborator(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                collaborator_id=self.supervisor.pk,
            )
        with self.assertRaises(ValidationError):
            reassign_ticket(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                new_assignee_id=self.supervisor.pk,
            )

    def test_supervisor_reassigns_unassigned_ticket_and_records_history(self):
        ticket = _create(self.supervisor, "Unassigned ticket")
        result = reassign_ticket(
            actor=self.supervisor,
            ticket_id=ticket.pk,
            new_assignee_id=self.agent.pk,
        )
        result.refresh_from_db()
        event = TicketEvent.objects.get(ticket=result, event_type=TicketEvent.EventType.REASSIGNMENT)
        self.assertEqual(result.assignee, self.agent)
        self.assertIsNone(event.old_assignee)
        self.assertEqual(event.new_assignee, self.agent)
        self.assertEqual(event.actor, self.supervisor)

    def test_reassigning_to_collaborator_promotes_them_atomically(self):
        TicketCollaborator.objects.create(
            ticket=self.ticket,
            user=self.other_agent,
            added_by=self.supervisor,
        )
        result = reassign_ticket(
            actor=self.supervisor,
            ticket_id=self.ticket.pk,
            new_assignee_id=self.other_agent.pk,
        )
        result.refresh_from_db()
        self.assertEqual(result.assignee, self.other_agent)
        self.assertFalse(TicketCollaborator.objects.filter(ticket=result, user=self.other_agent).exists())
        self.assertTrue(TicketEvent.objects.filter(
            ticket=result,
            event_type=TicketEvent.EventType.REASSIGNMENT,
            old_assignee=self.agent,
            new_assignee=self.other_agent,
            actor=self.supervisor,
        ).exists())
        self.client.force_login(self.supervisor)
        detail = self.client.get(reverse("ticket-detail", args=[result.pk]))
        self.assertContains(detail, "Reassigned from Agent to Other agent")

    def test_reassignment_rejects_noop_and_agents(self):
        with self.assertRaisesMessage(ValidationError, "already assigned"):
            reassign_ticket(
                actor=self.supervisor,
                ticket_id=self.ticket.pk,
                new_assignee_id=self.agent.pk,
            )
        with self.assertRaises(PermissionDenied):
            reassign_ticket(
                actor=self.agent,
                ticket_id=self.ticket.pk,
                new_assignee_id=self.other_agent.pk,
            )

    def test_reassignment_rolls_back_ticket_and_collaborator_if_event_insert_fails(self):
        TicketCollaborator.objects.create(
            ticket=self.ticket,
            user=self.other_agent,
            added_by=self.supervisor,
        )
        with patch("tickets.services.record_event", side_effect=ValidationError("event failure")):
            with self.assertRaisesMessage(ValidationError, "event failure"):
                reassign_ticket(
                    actor=self.supervisor,
                    ticket_id=self.ticket.pk,
                    new_assignee_id=self.other_agent.pk,
                )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee, self.agent)
        self.assertTrue(TicketCollaborator.objects.filter(ticket=self.ticket, user=self.other_agent).exists())
        self.assertFalse(TicketEvent.objects.filter(ticket=self.ticket, event_type=TicketEvent.EventType.REASSIGNMENT).exists())


class TicketQueueQueryTests(TestCase):
    def setUp(self):
        self.supervisor = _user("supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.other_supervisor = _user("other-supervisor@example.com", User.Role.SUPERVISOR, "Other supervisor")
        self.agent = _user("agent@example.com", User.Role.AGENT, "Agent")
        self.other_agent = _user("other@example.com", User.Role.AGENT, "Other agent")

    def test_supervisor_can_filter_tickets_assigned_to_another_supervisor(self):
        assigned = _create(self.supervisor, "Supervisor assignee", assignee=self.other_supervisor)
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"), {"assignee": self.other_supervisor.pk})
        self.assertEqual(_subjects(response), [assigned.subject])

    def test_supervisor_can_filter_tickets_assigned_to_an_inactive_user(self):
        assigned = _create(self.supervisor, "Inactive assignee", assignee=self.other_agent)
        self.other_agent.is_active = False
        self.other_agent.save(update_fields=["is_active"])
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"), {"assignee": self.other_agent.pk})
        self.assertEqual(_subjects(response), [assigned.subject])

    def test_assignee_choices_include_active_staff_and_only_assigned_inactive_users(self):
        inactive_assigned = _user("inactive-assigned@example.com", User.Role.AGENT, "Inactive assigned")
        inactive_unassigned = _user("inactive-empty@example.com", User.Role.AGENT, "Inactive empty")
        inactive_unassigned.is_active = False
        inactive_unassigned.save(update_fields=["is_active"])
        _create(self.supervisor, "Assigned to inactive", assignee=inactive_assigned)
        inactive_assigned.is_active = False
        inactive_assigned.save(update_fields=["is_active"])

        choices = set(
            TicketQueueFilterForm().fields["assignee"].queryset.values_list("pk", flat=True)
        )
        self.assertIn(self.agent.pk, choices)
        self.assertIn(self.other_agent.pk, choices)
        self.assertIn(self.supervisor.pk, choices)
        self.assertIn(self.other_supervisor.pk, choices)
        self.assertIn(inactive_assigned.pk, choices)
        self.assertNotIn(inactive_unassigned.pk, choices)

    def test_search_matches_subject_description_requester_name_and_email(self):
        records = (
            _create(self.agent, "needle in subject"),
            _create(self.agent, "Description match"),
            _create(self.agent, "Name match"),
            _create(self.agent, "Email match"),
        )
        records[1].description = "The needle is in the description."
        records[2].requester_name = "Needle requester"
        records[3].requester_email = "needle@example.com"
        for ticket in records[1:]:
            ticket.save()
        self.client.force_login(self.agent)
        response = self.client.get(reverse("ticket-list"), {"q": "needle"})
        self.assertEqual(set(_subjects(response)), {ticket.subject for ticket in records})

    def test_multiple_filters_combine(self):
        matching = _create(self.agent, "Combined filters")
        matching.status = Ticket.Status.OPEN
        matching.priority = Ticket.Priority.URGENT
        matching.category = Ticket.Category.BILLING
        matching.save()
        _create(self.agent, "Wrong priority")
        self.client.force_login(self.agent)
        response = self.client.get(reverse("ticket-list"), {
            "status": Ticket.Status.OPEN,
            "priority": Ticket.Priority.URGENT,
            "category": Ticket.Category.BILLING,
            "assignee": self.agent.pk,
        })
        self.assertEqual(_subjects(response), [matching.subject])
        self.assertEqual(response.context["ticket_count"], 1)

    def test_search_and_filters_never_expand_agent_scope(self):
        restricted = _create(self.other_agent, "restricted unique phrase")
        self.client.force_login(self.agent)
        response = self.client.get(reverse("ticket-list"), {
            "q": "restricted unique phrase",
            "assignee": self.other_agent.pk,
        })
        self.assertEqual(response.context["ticket_count"], 0)
        self.assertEqual(list(response.context["tickets"]), [])
        self.assertNotIn(restricted.subject, _subjects(response))

    def test_blank_assignee_filter_preserves_all_assignees_including_unassigned(self):
        unassigned = _create(self.supervisor, "Still unassigned")
        assigned = _create(self.supervisor, "Has assignee", assignee=self.agent)
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"), {"assignee": ""})
        self.assertEqual(set(_subjects(response)), {unassigned.subject, assigned.subject})

    def test_priority_sort_has_explicit_urgent_to_low_order(self):
        tickets = []
        for priority in (Ticket.Priority.LOW, Ticket.Priority.URGENT, Ticket.Priority.NORMAL, Ticket.Priority.HIGH):
            ticket = _create(self.supervisor, f"Priority {priority}", assignee=self.agent)
            ticket.priority = priority
            ticket.save(update_fields=["priority", "updated_at"])
            tickets.append(ticket)
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"), {"sort": "priority"})
        priorities = [ticket.priority for ticket in response.context["tickets"]]
        self.assertEqual(priorities, ["urgent", "high", "normal", "low"])

    def test_invalid_sort_is_rejected_and_uses_safe_default(self):
        old = _create(self.supervisor, "Older", assignee=self.agent)
        recent = _create(self.supervisor, "Recent", assignee=self.agent)
        Ticket.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=1))
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("ticket-list"), {"sort": "assignee__email"})
        self.assertIn("sort", response.context["filter_form"].errors)
        results = list(response.context["tickets"])
        self.assertEqual(results[:2], [recent, old])

    def test_all_listed_sort_options_are_safe_and_accepted(self):
        self.client.force_login(self.supervisor)
        for sort, _label in TicketQueueFilterForm.SORT_CHOICES:
            with self.subTest(sort=sort):
                response = self.client.get(reverse("ticket-list"), {"sort": sort})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("sort", response.context["filter_form"].errors)

    def test_pagination_is_sliced_and_preserves_search_filter_and_sort(self):
        for index in range(30):
            _create(self.supervisor, f"Page record {index:02}", assignee=self.agent)
        self.client.force_login(self.supervisor)
        params = {"q": "Page record", "priority": "high", "sort": "created"}
        response = self.client.get(reverse("ticket-list"), params)
        page_tickets = response.context["tickets"]
        self.assertEqual(len(page_tickets), 25)
        self.assertEqual(page_tickets.query.low_mark, 0)
        self.assertEqual(page_tickets.query.high_mark, 25)
        self.assertEqual(response.context["ticket_count"], 30)
        query = response.context["pagination_query"]
        self.assertIn("q=Page+record", query)
        self.assertIn("priority=high", query)
        self.assertIn("sort=created", query)
        self.assertNotIn("page=", query)
        self.assertContains(response, "page=2")

        second_page = self.client.get(reverse("ticket-list"), {**params, "page": "2"})
        self.assertEqual(second_page.context["page_obj"].number, 2)
        self.assertEqual(len(second_page.context["tickets"]), 5)


class SlaAlertTests(TestCase):
    NOW = timezone.datetime(2030, 3, 20, 12, 0, tzinfo=datetime_timezone.utc)

    def setUp(self):
        self.supervisor = _user("sla-supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("sla-agent@example.com", User.Role.AGENT, "Agent")
        self.other_agent = _user("sla-other@example.com", User.Role.AGENT, "Other agent")

    def _set_elapsed(self, ticket, elapsed, target=10_000, running_since=None):
        ticket.sla_elapsed_seconds = elapsed
        ticket.sla_target_seconds = target
        ticket.sla_running_since = running_since
        ticket.save(update_fields=["sla_elapsed_seconds", "sla_target_seconds", "sla_running_since", "updated_at"])
        ticket.sla_cycle.target_seconds = target
        ticket.sla_cycle.save(update_fields=["target_seconds"])

    def _alert_ticket(self, subject="SLA", assignee=None, elapsed=10_000, target=10_000):
        with patch("tickets.services.timezone.now", return_value=self.NOW):
            ticket = _create(self.supervisor, subject, assignee=assignee)
        self._set_elapsed(ticket, elapsed, target)
        return ticket

    def test_priority_specific_targets_initialize_ticket_and_cycle(self):
        expected = {
            Ticket.Priority.URGENT: 3_600,
            Ticket.Priority.HIGH: 14_400,
            Ticket.Priority.NORMAL: 28_800,
            Ticket.Priority.LOW: 86_400,
        }
        fields = _fields()
        fields.pop("priority")
        for priority, target in expected.items():
            with self.subTest(priority=priority):
                ticket = create_ticket(
                    actor=self.supervisor,
                    priority=priority,
                    assignee=self.agent,
                    **fields,
                )
                self.assertEqual(ticket.sla_target_seconds, target)
                self.assertEqual(ticket.sla_cycle.target_seconds, target)

    def test_warning_and_breach_exact_thresholds_and_breach_precedence(self):
        self.assertEqual(alert_state(6_399, 10_000), None)
        self.assertEqual(alert_state(6_400, 10_000), "warning")
        self.assertEqual(alert_state(9_999, 10_000), "warning")
        self.assertEqual(alert_state(10_000, 10_000), "breached")
        self.assertEqual(alert_state(10_001, 10_000), "breached")
        self.assertEqual(alert_state(0, 3_600), "warning")

        breached = self._alert_ticket("Exact breach")
        warning = self._alert_ticket("Exact warning", elapsed=6_400)
        outside = self._alert_ticket("Outside warning", elapsed=6_399)
        alerts = list(active_alerts(self.supervisor, self.NOW))
        by_ticket = {ticket.pk: ticket.alert_state for ticket in alerts}
        self.assertEqual(by_ticket[breached.pk], "breached")
        self.assertEqual(by_ticket[warning.pk], "warning")
        self.assertNotIn(outside.pk, by_ticket)

    def test_database_elapsed_annotation_uses_running_time_at_exact_boundary(self):
        warning = self._alert_ticket("Running warning", elapsed=0, target=10_000)
        warning.sla_running_since = self.NOW - timedelta(seconds=6_400)
        warning.save(update_fields=["sla_running_since", "updated_at"])
        breach = self._alert_ticket("Running breach", elapsed=0, target=10_000)
        breach.sla_running_since = self.NOW - timedelta(seconds=10_000)
        breach.save(update_fields=["sla_running_since", "updated_at"])
        alerts = {ticket.pk: ticket.alert_state for ticket in active_alerts(self.supervisor, self.NOW)}
        self.assertEqual(alerts[warning.pk], "warning")
        self.assertEqual(alerts[breach.pk], "breached")

    def test_future_running_marker_does_not_subtract_elapsed_seconds(self):
        ticket = self._alert_ticket("Future clock marker", elapsed=6_400, target=10_000)
        ticket.sla_running_since = self.NOW + timedelta(seconds=5)
        ticket.save(update_fields=["sla_running_since", "updated_at"])

        self.assertEqual(elapsed_seconds(ticket, self.NOW), 6_400)
        alert = active_alerts(self.supervisor, self.NOW).get(pk=ticket.pk)
        self.assertEqual(alert.current_sla_elapsed, 6_400)
        self.assertEqual(alert.alert_state, "warning")

    def test_pending_alert_is_hidden_and_reappears_immediately_when_resumed(self):
        ticket = self._alert_ticket("Pending breach", assignee=self.agent, elapsed=10_010)
        with patch("tickets.services.timezone.now", return_value=self.NOW):
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.PENDING)
        self.assertFalse(active_alerts(self.agent, self.NOW).filter(pk=ticket.pk).exists())

        resume_at = self.NOW + timedelta(days=2)
        with patch("tickets.services.timezone.now", return_value=resume_at):
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        self.assertEqual(ticket.sla_elapsed_seconds, 10_010)
        self.assertEqual(
            active_alerts(self.agent, resume_at).get(pk=ticket.pk).alert_state,
            "breached",
        )

    def test_archive_hides_alert_and_restore_retains_elapsed_time(self):
        ticket = self._alert_ticket("Archived breach", assignee=self.agent, elapsed=10_010)
        with patch("tickets.services.timezone.now", return_value=self.NOW):
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
            archive_ticket(actor=self.agent, ticket_id=ticket.pk)
        self.assertFalse(active_alerts(self.agent, self.NOW).filter(pk=ticket.pk).exists())

        restored_at = self.NOW + timedelta(days=1)
        with patch("tickets.services.timezone.now", return_value=restored_at):
            restore_ticket(actor=self.agent, ticket_id=ticket.pk)
        ticket.refresh_from_db()
        self.assertEqual(ticket.sla_elapsed_seconds, 10_010)
        self.assertEqual(
            active_alerts(self.agent, restored_at).get(pk=ticket.pk).alert_state,
            "breached",
        )

    def test_supervisor_assignee_and_collaborator_can_acknowledge(self):
        supervisor_ticket = self._alert_ticket("Supervisor can ack")
        assigned_ticket = self._alert_ticket("Assignee can ack", assignee=self.agent)
        shared_ticket = self._alert_ticket("Collaborator can ack", assignee=self.other_agent)
        TicketCollaborator.objects.create(
            ticket=shared_ticket,
            user=self.agent,
            added_by=self.supervisor,
        )

        supervisor_ack = acknowledge_sla_alert(actor=self.supervisor, ticket_id=supervisor_ticket.pk)
        assignee_ack = acknowledge_sla_alert(actor=self.agent, ticket_id=assigned_ticket.pk)
        collaborator_ack = acknowledge_sla_alert(actor=self.agent, ticket_id=shared_ticket.pk)
        self.assertEqual(supervisor_ack.acknowledged_by, self.supervisor)
        self.assertEqual(assignee_ack.acknowledged_by, self.agent)
        self.assertEqual(collaborator_ack.acknowledged_by, self.agent)

    def test_agent_cannot_acknowledge_ticket_outside_assigned_or_collaborator_scope(self):
        ticket = self._alert_ticket("Not accessible", assignee=self.other_agent)
        with self.assertRaises(Http404):
            acknowledge_sla_alert(actor=self.agent, ticket_id=ticket.pk)
        self.assertFalse(SlaAcknowledgement.objects.filter(cycle=ticket.sla_cycle).exists())

    def test_acknowledgement_is_unique_per_cycle_and_hides_alert_and_badge_only(self):
        ticket = self._alert_ticket("Acknowledged breach")
        self.client.force_login(self.supervisor)
        before_ack = self.client.get(reverse("sla-alert-list"))
        self.assertEqual(before_ack.context["sla_alert_count"], 1)
        first = acknowledge_sla_alert(actor=self.supervisor, ticket_id=ticket.pk)
        second = acknowledge_sla_alert(actor=self.supervisor, ticket_id=ticket.pk)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(SlaAcknowledgement.objects.filter(cycle=ticket.sla_cycle).count(), 1)
        self.assertFalse(active_alerts(self.supervisor, self.NOW).filter(pk=ticket.pk).exists())

        alerts_page = self.client.get(reverse("sla-alert-list"))
        self.assertEqual(alerts_page.context["sla_alert_count"], 0)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.context["breach_count"], 1)

    def test_acknowledgement_route_is_post_only_and_requires_login(self):
        ticket = self._alert_ticket("Route permission", assignee=self.other_agent)
        url = reverse("sla-alert-acknowledge", args=[ticket.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.supervisor)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)
        self.client.force_login(self.agent)
        response = self.client.post(url)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(SlaAcknowledgement.objects.filter(cycle=ticket.sla_cycle).exists())

    def test_resolved_reopen_keeps_acknowledgement_on_the_same_cycle(self):
        ticket = self._alert_ticket("Retained acknowledgement", assignee=self.agent)
        acknowledge_sla_alert(actor=self.agent, ticket_id=ticket.pk)
        with patch("tickets.services.timezone.now", return_value=self.NOW):
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
            transition_ticket(actor=self.agent, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        self.assertEqual(ticket.sla_cycle.acknowledgement.acknowledged_by, self.agent)
        self.assertFalse(active_alerts(self.agent, self.NOW).filter(pk=ticket.pk).exists())

    def test_closed_reopen_creates_new_cycle_with_new_acknowledgement_eligibility(self):
        ticket = self._alert_ticket("Fresh cycle", assignee=self.agent)
        old_cycle = ticket.sla_cycle
        acknowledge_sla_alert(actor=self.supervisor, ticket_id=ticket.pk)
        with patch("tickets.services.timezone.now", return_value=self.NOW):
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.RESOLVED)
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.CLOSED)
        reopen_at = self.NOW + timedelta(days=1)
        with patch("tickets.services.timezone.now", return_value=reopen_at):
            transition_ticket(actor=self.supervisor, ticket_id=ticket.pk, to_status=Ticket.Status.OPEN)
        ticket.refresh_from_db()
        self.assertNotEqual(ticket.sla_cycle_id, old_cycle.pk)
        self.assertFalse(SlaAcknowledgement.objects.filter(cycle=ticket.sla_cycle).exists())

        self._set_elapsed(ticket, ticket.sla_target_seconds, ticket.sla_target_seconds)
        self.assertEqual(active_alerts(self.supervisor, reopen_at).get(pk=ticket.pk).alert_state, "breached")
        fresh_ack = acknowledge_sla_alert(actor=self.supervisor, ticket_id=ticket.pk)
        self.assertEqual(fresh_ack.cycle_id, ticket.sla_cycle_id)
        self.assertEqual(SlaAcknowledgement.objects.count(), 2)


class DashboardTests(TestCase):
    NOW = timezone.datetime(2030, 3, 20, 12, 0, tzinfo=datetime_timezone.utc)

    def setUp(self):
        self.supervisor = _user("dashboard-supervisor@example.com", User.Role.SUPERVISOR, "Supervisor")
        self.agent = _user("dashboard-agent@example.com", User.Role.AGENT, "Agent")
        self.other_agent = _user("dashboard-other@example.com", User.Role.AGENT, "Other agent")

    def _event(self, ticket, event_at):
        with patch("django.utils.timezone.now", return_value=event_at):
            return TicketEvent.objects.create(
                ticket=ticket,
                actor=self.supervisor,
                event_type=TicketEvent.EventType.STATUS_CHANGE,
                old_status=Ticket.Status.OPEN,
                new_status=Ticket.Status.RESOLVED,
            )

    def test_dashboard_scope_is_global_for_supervisors_and_assigned_or_shared_for_agents(self):
        own = _create(self.supervisor, "Assigned", assignee=self.agent)
        shared = _create(self.supervisor, "Shared", assignee=self.other_agent)
        TicketCollaborator.objects.create(ticket=shared, user=self.agent, added_by=self.supervisor)
        private = _create(self.supervisor, "Other agent only", assignee=self.other_agent)
        week_start = self.NOW.replace(hour=0, minute=0) - timedelta(days=self.NOW.weekday())
        for ticket in (own, shared, private):
            self._event(ticket, week_start + timedelta(hours=1))

        supervisor_data = dashboard_data(self.supervisor, self.NOW)
        agent_data = dashboard_data(self.agent, self.NOW)
        self.assertEqual(supervisor_data["open_count"], 3)
        self.assertEqual(agent_data["open_count"], 2)
        self.assertEqual(sum(row["total"] for row in agent_data["status_counts"]), 2)
        self.assertEqual(
            {row["assignee_id"] for row in agent_data["workload"]},
            {None, self.agent.pk, self.other_agent.pk},
        )
        self.assertEqual(
            next(row["total"] for row in supervisor_data["workload"] if row["name"] == "Unassigned"),
            0,
        )
        self.assertEqual(supervisor_data["chart_values"][-1], 3)
        self.assertEqual(agent_data["chart_values"][-1], 2)

    def test_status_breakdown_includes_all_five_statuses_and_excludes_archived(self):
        statuses = list(Ticket.Status.values)
        for status in statuses:
            ticket = _create(self.supervisor, f"Status {status}", assignee=self.agent)
            ticket.status = status
            ticket.save(update_fields=["status", "updated_at"])
        archived = _create(self.supervisor, "Archived status", assignee=self.agent)
        archived.archived_at = self.NOW
        archived.save(update_fields=["archived_at", "updated_at"])

        data = dashboard_data(self.supervisor, self.NOW)
        self.assertEqual([row["value"] for row in data["status_counts"]], statuses)
        self.assertTrue(all(row["total"] == 1 for row in data["status_counts"]))

    def test_headlines_include_new_as_open_and_workload_has_unassigned_only_active_statuses(self):
        expected_counts = {"open_count": 3, "pending_count": 1}
        for status, assignee in (
            (Ticket.Status.NEW, self.agent),
            (Ticket.Status.OPEN, self.agent),
            (Ticket.Status.PENDING, self.agent),
            (Ticket.Status.NEW, None),
            (Ticket.Status.RESOLVED, self.agent),
            (Ticket.Status.CLOSED, self.agent),
        ):
            ticket = _create(self.supervisor, f"Work {status} {assignee}", assignee=assignee)
            ticket.status = status
            ticket.save(update_fields=["status", "updated_at"])
        archived = _create(self.supervisor, "Archived workload", assignee=self.agent)
        archived.status = Ticket.Status.OPEN
        archived.archived_at = self.NOW
        archived.save(update_fields=["status", "archived_at", "updated_at"])

        data = dashboard_data(self.supervisor, self.NOW)
        self.assertEqual((data["open_count"], data["pending_count"]), (3, 1))
        workload = {row["name"]: row["total"] for row in data["workload"]}
        self.assertEqual(workload, {"Agent": 3, "Unassigned": 1})

    def test_breach_headline_ignores_acknowledgement_but_excludes_pending_and_archived(self):
        breach = _create(self.supervisor, "Breach", assignee=self.agent)
        breach.sla_elapsed_seconds = breach.sla_target_seconds
        breach.sla_running_since = None
        breach.save(update_fields=["sla_elapsed_seconds", "sla_running_since", "updated_at"])
        acknowledge_sla_alert(actor=self.supervisor, ticket_id=breach.pk)
        pending = _create(self.supervisor, "Pending breach", assignee=self.agent)
        pending.status = Ticket.Status.PENDING
        pending.sla_elapsed_seconds = pending.sla_target_seconds
        pending.sla_running_since = None
        pending.save(update_fields=["status", "sla_elapsed_seconds", "sla_running_since", "updated_at"])
        archived = _create(self.supervisor, "Archived breach", assignee=self.agent)
        archived.sla_elapsed_seconds = archived.sla_target_seconds
        archived.sla_running_since = None
        archived.archived_at = self.NOW
        archived.save(update_fields=["sla_elapsed_seconds", "sla_running_since", "archived_at", "updated_at"])

        self.assertEqual(dashboard_data(self.supervisor, self.NOW)["breach_count"], 1)

    def test_resolved_this_week_counts_distinct_tickets_even_if_now_closed(self):
        week_start = self.NOW.replace(hour=0, minute=0) - timedelta(days=self.NOW.weekday())
        closed = _create(self.supervisor, "Resolved then closed", assignee=self.agent)
        closed.status = Ticket.Status.CLOSED
        closed.save(update_fields=["status", "updated_at"])
        self._event(closed, week_start + timedelta(hours=2))
        self._event(closed, week_start + timedelta(hours=3))
        previous = _create(self.supervisor, "Previous week", assignee=self.agent)
        self._event(previous, week_start - timedelta(seconds=1))
        archived = _create(self.supervisor, "Archived this week", assignee=self.agent)
        archived.archived_at = self.NOW
        archived.save(update_fields=["archived_at", "updated_at"])
        self._event(archived, week_start + timedelta(hours=4))
        next_week = _create(self.supervisor, "Next week", assignee=self.agent)
        self._event(next_week, week_start + timedelta(days=7))

        self.assertEqual(dashboard_data(self.supervisor, self.NOW)["resolved_this_week"], 1)

    def test_chart_has_eight_monday_utc_weeks_zero_values_and_distinct_tickets(self):
        current_start = self.NOW.replace(hour=0, minute=0) - timedelta(days=self.NOW.weekday())
        first_start = current_start - timedelta(weeks=7)
        expected = [1, 0, 1, 0, 0, 0, 0, 1]
        for offset in (0, 2, 7):
            ticket = _create(self.supervisor, f"Resolved week {offset}", assignee=self.agent)
            self._event(ticket, first_start + timedelta(weeks=offset, hours=1))
            if offset == 2:
                self._event(ticket, first_start + timedelta(weeks=offset, hours=2))
        old = _create(self.supervisor, "Outside chart", assignee=self.agent)
        self._event(old, first_start - timedelta(seconds=1))
        archived = _create(self.supervisor, "Archived history", assignee=self.agent)
        archived.archived_at = self.NOW
        archived.save(update_fields=["archived_at", "updated_at"])
        self._event(archived, first_start + timedelta(weeks=1, hours=1))
        expected[1] = 1

        data = dashboard_data(self.supervisor, self.NOW)
        self.assertEqual(len(data["chart_labels"]), 8)
        self.assertEqual(data["chart_values"], expected)
        self.assertEqual(data["chart_range_start"], first_start)

    def test_dashboard_views_and_chart_js_render(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New and Open")
        self.assertContains(response, "chart.umd.min.js")
        self.assertContains(response, "resolution-chart-data")

    def test_alert_list_shows_warning_and_breach_and_uses_role_scope(self):
        visible_breach = _create(self.supervisor, "Visible breach", assignee=self.agent)
        self._set_visible_elapsed(visible_breach, visible_breach.sla_target_seconds)
        private = _create(self.supervisor, "Private breach", assignee=self.other_agent)
        self._set_visible_elapsed(private, private.sla_target_seconds)
        warning = _create(self.supervisor, "Visible warning", assignee=self.agent)
        self._set_visible_elapsed(warning, warning.sla_target_seconds - 1)
        self.client.force_login(self.agent)
        response = self.client.get(reverse("sla-alert-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Visible breach")
        self.assertContains(response, "Visible warning")
        self.assertNotContains(response, "Private breach")

    def _set_visible_elapsed(self, ticket, elapsed):
        ticket.sla_elapsed_seconds = elapsed
        ticket.sla_running_since = None
        ticket.save(update_fields=["sla_elapsed_seconds", "sla_running_since", "updated_at"])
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
