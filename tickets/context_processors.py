from django.utils import timezone

from tickets.sla_alerts import active_alerts


def sla_alert_badge(request):
    if not request.user.is_authenticated:
        return {"sla_alert_count": 0}
    return {"sla_alert_count": active_alerts(request.user, timezone.now()).count()}
