from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from tickets.forms import TicketCreateForm
from tickets.models import Ticket
from tickets.permissions import can_view_ticket, visible_tickets
from tickets.services import create_ticket


@login_required
def ticket_list(request):
    tickets = visible_tickets(request.user).order_by("-updated_at", "-id")
    return render(
        request,
        "tickets/list.html",
        {"tickets": tickets, "ticket_count": tickets.count()},
    )


@login_required
def ticket_detail(request, ticket_id):
    ticket = get_object_or_404(
        Ticket.objects.select_related("assignee", "created_by").prefetch_related(
            "collaborators__user"
        ),
        pk=ticket_id,
    )
    # Same response as a missing ticket, so an agent cannot probe ids.
    if not can_view_ticket(request.user, ticket):
        raise Http404("Ticket not found.")
    return render(
        request,
        "tickets/detail.html",
        {"ticket": ticket, "target_hours": ticket.sla_target_seconds // 3600},
    )


@login_required
def ticket_create(request):
    form = TicketCreateForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = create_ticket(
            actor=request.user,
            subject=form.cleaned_data["subject"],
            description=form.cleaned_data["description"],
            requester_name=form.cleaned_data["requester_name"],
            requester_email=form.cleaned_data["requester_email"],
            priority=form.cleaned_data["priority"],
            category=form.cleaned_data["category"],
            assignee=form.cleaned_data.get("assignee"),
        )
        messages.success(request, f"Ticket #{ticket.pk} created.")
        return redirect("ticket-detail", ticket_id=ticket.pk)
    return render(request, "tickets/form.html", {"form": form})
