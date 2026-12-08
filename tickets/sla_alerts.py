"""Request-time SLA alert calculations shared by pages and the dashboard."""

from datetime import timedelta

from django.db.models import (
    Case,
    ExpressionWrapper,
    F,
    IntegerField,
    Q,
    Value,
    When,
)
from django.db.models.functions import Cast, Extract, Floor, Greatest
from django.utils import timezone

from tickets.models import Ticket
from tickets.permissions import visible_tickets


WARNING_WINDOW_SECONDS = 60 * 60


def elapsed_seconds(ticket, now):
    """Return the current cycle elapsed time at an aware point in time."""

    elapsed = ticket.sla_elapsed_seconds
    if ticket.sla_running_since is not None:
        elapsed += max(0, int((now - ticket.sla_running_since).total_seconds()))
    return elapsed


def alert_state(elapsed, target):
    if elapsed >= target:
        return "breached"
    remaining = target - elapsed
    if 0 < remaining <= WARNING_WINDOW_SECONDS:
        return "warning"
    return None


def with_current_elapsed(queryset, now=None):
    """Annotate elapsed seconds in PostgreSQL so filtering stays database-side."""

    now = now or timezone.now()
    running_seconds = Greatest(
        Cast(
            Floor(Extract(Value(now) - F("sla_running_since"), "epoch")),
            IntegerField(),
        ),
        Value(0, output_field=IntegerField()),
    )
    return queryset.annotate(
        current_sla_elapsed=Case(
            When(sla_running_since__isnull=True, then=F("sla_elapsed_seconds")),
            default=ExpressionWrapper(
                F("sla_elapsed_seconds") + running_seconds,
                output_field=IntegerField(),
            ),
            output_field=IntegerField(),
        )
    ).annotate(
        current_sla_remaining=ExpressionWrapper(
            F("sla_target_seconds") - F("current_sla_elapsed"),
            output_field=IntegerField(),
        )
    )


def current_breaches(queryset, now=None):
    """Current non-archived New/Open breaches, including acknowledged cycles."""

    queryset = queryset.filter(
        status__in=[Ticket.Status.NEW, Ticket.Status.OPEN],
        sla_cycle__isnull=False,
        sla_cycle__ended_at__isnull=True,
    )
    return with_current_elapsed(queryset, now).filter(
        current_sla_elapsed__gte=F("sla_target_seconds")
    )


def active_alerts(user, now=None):
    """Visible, unacknowledged New/Open warning and breached tickets."""

    queryset = visible_tickets(user).filter(
        status__in=[Ticket.Status.NEW, Ticket.Status.OPEN],
        sla_cycle__isnull=False,
        sla_cycle__ended_at__isnull=True,
        sla_cycle__acknowledgement__isnull=True,
    )
    queryset = with_current_elapsed(queryset, now).annotate(
        alert_state=Case(
            When(current_sla_elapsed__gte=F("sla_target_seconds"), then=Value("breached")),
            When(
                current_sla_remaining__gt=0,
                current_sla_remaining__lte=WARNING_WINDOW_SECONDS,
                then=Value("warning"),
            ),
            default=Value(""),
        )
    )
    return queryset.filter(Q(alert_state="breached") | Q(alert_state="warning")).select_related(
        "sla_cycle", "assignee"
    ).order_by("alert_state", "current_sla_remaining", "-updated_at", "pk")


def duration_label(seconds):
    seconds = abs(int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"
