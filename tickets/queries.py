"""Validated, database-side filtering and ordering for the ticket queue."""

from django.db.models import Case, IntegerField, Q, Value, When

from tickets.forms import TicketQueueFilterForm
from tickets.models import Ticket


SORT_FIELDS = {
    "updated": ("-updated_at", "-pk"),
    "updated_asc": ("updated_at", "pk"),
    "created": ("-created_at", "-pk"),
    "created_asc": ("created_at", "pk"),
}


def filter_ticket_queue(queryset, params):
    """Apply validated filters to an already visibility-scoped queryset."""

    form = TicketQueueFilterForm(params)
    form.is_valid()
    values = form.cleaned_data

    search = values.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(subject__icontains=search)
            | Q(description__icontains=search)
            | Q(requester_name__icontains=search)
            | Q(requester_email__icontains=search)
        )
    for field in ("status", "priority", "category"):
        value = values.get(field)
        if value:
            queryset = queryset.filter(**{field: value})
    assignee = values.get("assignee")
    if assignee:
        queryset = queryset.filter(assignee=assignee)

    sort = values.get("sort") or "updated"
    queryset = _sort_queryset(queryset, sort)
    return form, queryset


def _sort_queryset(queryset, sort):
    if sort in SORT_FIELDS:
        return queryset.order_by(*SORT_FIELDS[sort])

    if sort.startswith("priority"):
        priority_order = Case(
            When(priority=Ticket.Priority.URGENT, then=Value(0)),
            When(priority=Ticket.Priority.HIGH, then=Value(1)),
            When(priority=Ticket.Priority.NORMAL, then=Value(2)),
            When(priority=Ticket.Priority.LOW, then=Value(3)),
            output_field=IntegerField(),
        )
        direction = "-" if sort == "priority_asc" else ""
        return queryset.annotate(_priority_order=priority_order).order_by(
            f"{direction}_priority_order",
            "-pk" if not direction else "pk",
        )

    status_order = Case(
        When(status=Ticket.Status.NEW, then=Value(0)),
        When(status=Ticket.Status.OPEN, then=Value(1)),
        When(status=Ticket.Status.PENDING, then=Value(2)),
        When(status=Ticket.Status.RESOLVED, then=Value(3)),
        When(status=Ticket.Status.CLOSED, then=Value(4)),
        output_field=IntegerField(),
    )
    direction = "-" if sort == "status_desc" else ""
    return queryset.annotate(_status_order=status_order).order_by(
        f"{direction}_status_order",
        "-pk" if not direction else "pk",
    )
