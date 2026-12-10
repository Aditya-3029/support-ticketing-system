"""Validated, database-side filtering and ordering for the ticket queue."""

import re

from django.utils import timezone
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import QueryDict

from tickets.dashboard import utc_week_bounds
from tickets.forms import TicketQueueFilterForm
from tickets.models import Ticket, TicketEvent
from tickets.sla_alerts import current_breaches


SORT_FIELDS = {
    "updated": ("-updated_at", "-pk"),
    "updated_asc": ("updated_at", "pk"),
    "created": ("-created_at", "-pk"),
    "created_asc": ("created_at", "pk"),
}


def filter_ticket_queue(queryset, params, *, now=None):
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

    dashboard_scope = values.get("dashboard_scope")
    if dashboard_scope == "open":
        queryset = queryset.filter(status__in=[Ticket.Status.NEW, Ticket.Status.OPEN])
    elif dashboard_scope == "pending":
        queryset = queryset.filter(status=Ticket.Status.PENDING)
    elif dashboard_scope == "resolved_this_week":
        week_start, next_week = utc_week_bounds(now or timezone.now())
        queryset = queryset.filter(
            events__event_type=TicketEvent.EventType.STATUS_CHANGE,
            events__new_status=Ticket.Status.RESOLVED,
            events__created_at__gte=week_start,
            events__created_at__lt=next_week,
        ).distinct()
    elif dashboard_scope == "breached":
        queryset = current_breaches(queryset, now or timezone.now())

    sort = values.get("sort") or "updated"
    queryset = _sort_queryset(queryset, sort)
    return form, queryset


def safe_queue_return_query(params, *, include_page=False, page_number=None):
    """Build a canonical queue URL from only validated queue parameters."""

    if isinstance(params, str):
        if len(params) > 2048:
            return ""
        params = QueryDict(params)

    form = TicketQueueFilterForm(params)
    form.is_valid()
    values = form.cleaned_data
    safe_params = QueryDict("", mutable=True)

    for field_name in ("q", "status", "priority", "category", "assignee", "dashboard_scope"):
        value = values.get(field_name)
        if field_name == "assignee" and value is not None:
            value = value.pk
        if value not in (None, ""):
            safe_params[field_name] = str(value)

    # Persist the effective sort, including the queue's default.
    safe_params["sort"] = values.get("sort") or "updated"

    if include_page:
        if page_number is not None:
            safe_params["page"] = str(page_number)
        else:
            raw_page = params.get("page", "")
            if re.fullmatch(r"[0-9]{1,9}", raw_page) and int(raw_page) > 0:
                safe_params["page"] = str(int(raw_page))

    return safe_params.urlencode()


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
