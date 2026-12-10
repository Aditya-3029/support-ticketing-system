"""Role-scoped, database-aggregated dashboard data."""

from datetime import timedelta, timezone as datetime_timezone

from django.db.models import Count, Q
from django.db.models.functions import TruncWeek

from accounts.models import User
from tickets.models import Ticket, TicketEvent
from tickets.permissions import visible_tickets
from tickets.sla_alerts import current_breaches


ACTIVE_WORK_STATUSES = [Ticket.Status.NEW, Ticket.Status.OPEN, Ticket.Status.PENDING]


def _week_start(now):
    utc_now = now.astimezone(datetime_timezone.utc)
    midnight = utc_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight - timedelta(days=midnight.weekday())


def utc_week_bounds(now):
    """Return the dashboard's current Monday-to-Monday UTC week bounds."""

    start = _week_start(now)
    return start, start + timedelta(days=7)


def _all_ticket_scope(user):
    queryset = Ticket.objects.all()
    if user.role == User.Role.SUPERVISOR:
        return queryset
    return queryset.filter(Q(assignee=user) | Q(collaborators__user=user)).distinct()


def dashboard_data(user, now):
    active = visible_tickets(user)
    counts = active.aggregate(
        open_count=Count("pk", filter=Q(status__in=[Ticket.Status.NEW, Ticket.Status.OPEN])),
        pending_count=Count("pk", filter=Q(status=Ticket.Status.PENDING)),
    )

    status_counts = {status: 0 for status, _label in Ticket.Status.choices}
    for row in active.values("status").annotate(total=Count("pk")):
        status_counts[row["status"]] = row["total"]

    workload = [
        {
            "assignee_id": row["assignee_id"],
            "name": row["assignee__full_name"] or "Unassigned",
            "total": row["total"],
        }
        for row in active.filter(status__in=ACTIVE_WORK_STATUSES)
        .values("assignee_id", "assignee__full_name")
        .annotate(total=Count("pk"))
        .order_by("assignee__full_name", "assignee_id")
    ]
    if not any(row["assignee_id"] is None for row in workload):
        workload.append({"assignee_id": None, "name": "Unassigned", "total": 0})

    week_start, next_week = utc_week_bounds(now)
    resolved_this_week = (
        TicketEvent.objects.filter(
            ticket__in=active,
            event_type=TicketEvent.EventType.STATUS_CHANGE,
            new_status=Ticket.Status.RESOLVED,
            created_at__gte=week_start,
            created_at__lt=next_week,
        )
        .values("ticket_id")
        .distinct()
        .count()
    )

    first_week = week_start - timedelta(weeks=7)
    chart_scope = _all_ticket_scope(user)
    weekly_counts = (
        TicketEvent.objects.filter(
            ticket__in=chart_scope,
            event_type=TicketEvent.EventType.STATUS_CHANGE,
            new_status=Ticket.Status.RESOLVED,
            created_at__gte=first_week,
            created_at__lt=next_week,
        )
        .annotate(week=TruncWeek("created_at", tzinfo=datetime_timezone.utc))
        .values("week")
        .annotate(total=Count("ticket_id", distinct=True))
    )
    counts_by_week = {row["week"].date(): row["total"] for row in weekly_counts}
    chart_labels = []
    chart_values = []
    for offset in range(8):
        week = first_week + timedelta(weeks=offset)
        chart_labels.append(week.strftime("%b %d"))
        chart_values.append(counts_by_week.get(week.date(), 0))

    return {
        **counts,
        "breach_count": current_breaches(active, now).count(),
        "status_counts": [
            {"value": value, "label": label, "total": status_counts[value]}
            for value, label in Ticket.Status.choices
        ],
        "workload": workload,
        "resolved_this_week": resolved_this_week,
        "chart_labels": chart_labels,
        "chart_values": chart_values,
        "chart_range_start": first_week,
        "chart_range_end": next_week,
    }
