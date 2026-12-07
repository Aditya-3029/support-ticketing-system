from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import User
from tickets.models import Ticket, TicketCollaborator
from tickets.services import create_ticket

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


class Command(BaseCommand):
    help = "Create one supervisor, two agents, and a small queue that shows role scope."

    def handle(self, *args, **options):
        users = {spec["email"]: _upsert_user(spec) for spec in DEMO_USERS}
        supervisor = users["supervisor@example.com"]
        agent_one = users["agent.one@example.com"]
        agent_two = users["agent.two@example.com"]

        own = _ticket(
            "VPN client fails after sleep",
            actor=agent_one,
            priority="high",
            category="bug",
        )
        other = _ticket(
            "Invoice 1042 charged twice",
            actor=agent_two,
            priority="urgent",
            category="billing",
        )
        unassigned = _ticket(
            "Office wifi drops every afternoon",
            actor=supervisor,
            priority="normal",
            category="how_to",
            assignee=None,
        )
        shared = _ticket(
            "Badge count stuck on the shared inbox",
            actor=supervisor,
            priority="low",
            category="bug",
            assignee=agent_two,
        )
        archived = _ticket(
            "Old keyboard request",
            actor=agent_one,
            priority="low",
            category="other",
        )
        # The flag hides the row from the default queue. Pausing the clock
        # belongs to the SLA session, so this seed row does not change it.
        if archived.archived_at is None:
            archived.archived_at = timezone.now()
            archived.save(update_fields=["archived_at", "updated_at"])

        TicketCollaborator.objects.get_or_create(
            ticket=shared,
            user=agent_one,
            defaults={"added_by": supervisor},
        )

        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
        self.stdout.write("Password for every demo account: " + DEMO_PASSWORD)
        self.stdout.write("supervisor@example.com sees every ticket that is not archived.")
        self.stdout.write("agent.one@example.com sees the VPN ticket and the shared badge ticket.")
        self.stdout.write("agent.two@example.com sees the invoice ticket and the shared badge ticket.")
        self.stdout.write(
            f"Hidden from every default queue: ticket #{archived.pk} (archived). "
            f"Unassigned ticket #{unassigned.pk} is visible to the supervisor only."
        )
        self.stdout.write(
            f"Created or reused tickets #{own.pk}, #{other.pk}, #{unassigned.pk}, #{shared.pk}."
        )


def _upsert_user(spec):
    user, created = User.objects.get_or_create(
        email=spec["email"],
        defaults={
            "full_name": spec["full_name"],
            "role": spec["role"],
            "is_active": True,
        },
    )
    if not created:
        user.full_name = spec["full_name"]
        user.role = spec["role"]
        user.is_active = True
    user.set_password(DEMO_PASSWORD)
    user.save()
    return user


def _ticket(subject, *, actor, priority, category, assignee=None):
    existing = Ticket.objects.filter(subject=subject).order_by("id").first()
    if existing is not None:
        return existing
    kwargs = {
        "actor": actor,
        "subject": subject,
        "description": f"Seeded ticket: {subject}",
        "requester_name": "Office requester",
        "requester_email": "requester@example.com",
        "priority": priority,
        "category": category,
    }
    if actor.role == User.Role.SUPERVISOR:
        kwargs["assignee"] = assignee
    return create_ticket(**kwargs)
