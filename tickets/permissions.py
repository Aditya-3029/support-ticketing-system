from django.db.models import Q

from accounts.models import User
from tickets.models import Ticket


def visible_tickets(user):
    """Tickets this user is allowed to see in the default queue.

    Archived tickets stay out of every default queue. Agents see a ticket
    only when they are the assignee or a collaborator. Supervisors see the
    rest, including tickets with no assignee.
    """

    queryset = Ticket.objects.select_related("assignee").filter(archived_at__isnull=True)
    if user.role == User.Role.SUPERVISOR:
        return queryset
    return queryset.filter(Q(assignee=user) | Q(collaborators__user=user)).distinct()


def can_view_ticket(user, ticket):
    """Whether this user may open the ticket, including an archived one."""

    if not user.is_authenticated or not user.is_active:
        return False
    if user.role == User.Role.SUPERVISOR:
        return True
    if ticket.assignee_id == user.id:
        return True
    return ticket.collaborators.filter(user=user).exists()


def can_act_on_ticket(user, ticket):
    """Current Session 2 ticket actions use the same scope as ticket reads."""

    return can_view_ticket(user, ticket)
