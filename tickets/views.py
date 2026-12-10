from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
import csv
import unicodedata

from django.http import Http404, QueryDict, StreamingHttpResponse
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from tickets.dashboard import dashboard_data
from tickets.bulk_actions import process_bulk_action
from tickets.forms import (
    BulkTicketActionForm,
    TicketCollaboratorForm,
    TicketCreateForm,
    TicketEditForm,
    TicketQueueFilterForm,
    TicketReassignForm,
    TicketReplyForm,
    TicketTransitionForm,
)
from tickets.history import ticket_timeline
from tickets.lifecycle import reopen_deadline, transition_options
from tickets.models import Reply, Ticket
from tickets.permissions import can_act_on_ticket, can_view_ticket, visible_tickets
from tickets.queries import filter_ticket_queue, safe_queue_return_query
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
from tickets.sla_alerts import active_alerts, duration_label


PAGE_SIZE = 25


@login_required
def dashboard(request):
    data = dashboard_data(request.user, timezone.now())
    return render(
        request,
        "tickets/dashboard.html",
        {
            **data,
            "chart_payload": {"labels": data["chart_labels"], "values": data["chart_values"]},
        },
    )


@login_required
def sla_alert_list(request):
    now = timezone.now()
    alerts = []
    for ticket in active_alerts(request.user, now):
        breached = ticket.alert_state == "breached"
        duration = (
            ticket.current_sla_elapsed - ticket.sla_target_seconds
            if breached
            else ticket.current_sla_remaining
        )
        alerts.append({
            "ticket": ticket,
            "state": ticket.alert_state,
            "duration_label": duration_label(duration),
            "duration_caption": "Overdue by" if breached else "Time remaining",
        })
    return render(request, "tickets/alerts.html", {"alerts": alerts})


@login_required
@require_POST
def sla_alert_acknowledge(request, ticket_id):
    try:
        acknowledge_sla_alert(actor=request.user, ticket_id=ticket_id)
    except ValidationError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "SLA alert acknowledged for this cycle.")
    return redirect("sla-alert-list")


@login_required
def ticket_list(request):
    # Keep the role-scoped queryset as the base for every user-controlled query.
    filter_form, queryset = filter_ticket_queue(visible_tickets(request.user), request.GET)
    page_obj = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    pagination_query = safe_queue_return_query(request.GET)
    bulk_return_query = safe_queue_return_query(
        request.GET,
        include_page="page" in request.GET,
        page_number=page_obj.number,
    )
    return render(
        request,
        "tickets/list.html",
        {
            "tickets": page_obj.object_list,
            "ticket_count": page_obj.paginator.count,
            "page_obj": page_obj,
            "filter_form": filter_form,
            "pagination_query": pagination_query,
            "csv_export_query": pagination_query,
            "bulk_return_query": bulk_return_query,
            "bulk_action_form": (
                BulkTicketActionForm()
                if request.user.role == User.Role.SUPERVISOR
                else None
            ),
        },
    )


@login_required
@require_GET
def ticket_csv_export(request):
    if request.user.role != User.Role.SUPERVISOR or not request.user.is_active:
        raise PermissionDenied("Only supervisors can export tickets.")

    _, queryset = filter_ticket_queue(visible_tickets(request.user), request.GET)

    class Echo:
        def write(self, value):
            return value

    writer = csv.writer(Echo())
    headers = [
        "Ticket ID", "Subject", "Requester name", "Requester email", "Priority",
        "Category", "Status", "Assignee", "Created timestamp", "Updated timestamp",
    ]

    def safe_cell(value):
        text = "" if value is None else str(value)
        first_significant = next(
            (
                char
                for char in text
                if not (char.isspace() or unicodedata.category(char).startswith("C"))
            ),
            "",
        )
        if first_significant in {"=", "+", "-", "@"}:
            return "'" + text
        return text

    def rows():
        yield writer.writerow(headers)
        for ticket in queryset.iterator(chunk_size=500):
            values = [
                ticket.pk,
                ticket.subject,
                ticket.requester_name,
                ticket.requester_email,
                ticket.get_priority_display(),
                ticket.get_category_display(),
                ticket.get_status_display(),
                ticket.assignee.full_name if ticket.assignee else "Unassigned",
                ticket.created_at.isoformat(),
                ticket.updated_at.isoformat(),
            ]
            yield writer.writerow([safe_cell(value) for value in values])

    response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="support-tickets.csv"'
    return response


@login_required
@require_POST
def ticket_bulk_action(request):
    if request.user.role != User.Role.SUPERVISOR or not request.user.is_active:
        raise PermissionDenied("Only supervisors can perform bulk ticket actions.")

    form = BulkTicketActionForm(request.POST)
    valid = form.is_valid()
    request_error = None if valid else _bulk_form_error(form)
    results = process_bulk_action(
        actor=request.user,
        selected_ids=request.POST.getlist("ticket_ids"),
        action=form.cleaned_data.get("action", request.POST.get("action", "")),
        new_assignee_id=(
            form.cleaned_data.get("assignee").pk
            if form.cleaned_data.get("assignee")
            else None
        ),
        request_error=request_error,
    )
    return render(
        request,
        "tickets/bulk_results.html",
        {
            "results": results,
            "empty_selection": not request.POST.getlist("ticket_ids"),
            "return_query": safe_queue_return_query(
                request.POST.get("return_query", ""),
                include_page=True,
            ),
        },
    )


def _bulk_form_error(form):
    errors = [str(error) for error in form.non_field_errors()]
    for field_name, field_errors in form.errors.items():
        if field_name == "__all__":
            continue
        errors.extend(str(error) for error in field_errors)
    return "; ".join(errors) or "Correct the bulk action details and try again."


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
    reply_form = TicketReplyForm()
    return render(
        request,
        "tickets/detail.html",
        {
            "ticket": ticket,
            "target_hours": ticket.sla_target_seconds // 3600,
            "timeline": ticket_timeline(ticket),
            "transition_form": TicketTransitionForm(),
            "transition_options": transition_options(ticket, request.user),
            "reply_form": reply_form,
            "can_act": can_act_on_ticket(request.user, ticket),
            "reopen_deadline": reopen_deadline(ticket),
            "is_supervisor": request.user.role == User.Role.SUPERVISOR,
            "collaborator_form": TicketCollaboratorForm(),
            "reassign_form": TicketReassignForm(initial={"assignee": ticket.assignee_id}),
        },
    )


@login_required
def ticket_collaborator_add(request, ticket_id):
    _require_supervisor_request(request)
    if request.method != "POST":
        return redirect("ticket-detail", ticket_id=ticket_id)
    form = TicketCollaboratorForm(request.POST)
    if form.is_valid():
        try:
            add_collaborator(
                actor=request.user,
                ticket_id=ticket_id,
                collaborator_id=form.cleaned_data["collaborator"].pk,
            )
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Collaborator added.")
    else:
        messages.error(request, "Choose an active agent to add as a collaborator.")
    return redirect("ticket-detail", ticket_id=ticket_id)


@login_required
def ticket_collaborator_remove(request, ticket_id, collaborator_id):
    _require_supervisor_request(request)
    if request.method == "POST":
        try:
            remove_collaborator(
                actor=request.user,
                ticket_id=ticket_id,
                collaborator_id=collaborator_id,
            )
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Collaborator removed.")
    return redirect("ticket-detail", ticket_id=ticket_id)


@login_required
def ticket_reassign(request, ticket_id):
    _require_supervisor_request(request)
    if request.method != "POST":
        return redirect("ticket-detail", ticket_id=ticket_id)
    form = TicketReassignForm(request.POST)
    if form.is_valid():
        try:
            reassign_ticket(
                actor=request.user,
                ticket_id=ticket_id,
                new_assignee_id=form.cleaned_data["assignee"].pk,
            )
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Ticket reassigned.")
    else:
        messages.error(request, "Choose an active agent for reassignment.")
    return redirect("ticket-detail", ticket_id=ticket_id)


@login_required
def ticket_edit(request, ticket_id):
    ticket = _action_ticket(request, ticket_id)
    if request.method == "POST":
        form = TicketEditForm(request.POST, instance=ticket)
        if form.is_valid():
            try:
                edit_ticket(actor=request.user, ticket_id=ticket_id, values=form.cleaned_data)
            except (ValidationError, PermissionDenied) as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Ticket details updated.")
                return redirect("ticket-detail", ticket_id=ticket_id)
    else:
        form = TicketEditForm(instance=ticket)
    return render(request, "tickets/form.html", {"form": form, "ticket": ticket, "editing": True})


@login_required
def ticket_reply(request, ticket_id):
    if request.method != "POST":
        return redirect("ticket-detail", ticket_id=ticket_id)
    ticket = _action_ticket(request, ticket_id)
    form = TicketReplyForm(request.POST)
    if form.is_valid():
        try:
            add_reply(actor=request.user, ticket_id=ticket_id, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Reply recorded.")
            return redirect("ticket-detail", ticket_id=ticket_id)
    return _detail_with_reply_form(request, ticket, form)


@login_required
def ticket_transition(request, ticket_id):
    if request.method != "POST":
        return redirect("ticket-detail", ticket_id=ticket_id)
    ticket = _action_ticket(request, ticket_id)
    form = TicketTransitionForm(request.POST)
    if form.is_valid():
        try:
            transition_ticket(actor=request.user, ticket_id=ticket_id, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Ticket status updated.")
    else:
        messages.error(request, "Choose a valid ticket status.")
    return redirect("ticket-detail", ticket_id=ticket_id)


@login_required
def ticket_archive(request, ticket_id):
    if request.method == "POST":
        try:
            archive_ticket(actor=request.user, ticket_id=ticket_id)
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Ticket archived.")
    return redirect("ticket-detail", ticket_id=ticket_id)


@login_required
def ticket_restore(request, ticket_id):
    if request.method == "POST":
        try:
            restore_ticket(actor=request.user, ticket_id=ticket_id)
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Ticket restored.")
    return redirect("ticket-detail", ticket_id=ticket_id)


def _action_ticket(request, ticket_id):
    ticket = get_object_or_404(Ticket, pk=ticket_id)
    if not can_act_on_ticket(request.user, ticket):
        raise Http404("Ticket not found.")
    return ticket


def _require_supervisor_request(request):
    if request.user.role != User.Role.SUPERVISOR:
        raise PermissionDenied("Only supervisors can manage collaborators or reassign tickets.")


def _detail_with_reply_form(request, ticket, reply_form):
    return render(request, "tickets/detail.html", {
        "ticket": ticket,
        "target_hours": ticket.sla_target_seconds // 3600,
        "timeline": ticket_timeline(ticket),
        "transition_form": TicketTransitionForm(),
        "transition_options": transition_options(ticket, request.user),
        "reply_form": reply_form,
        "can_act": can_act_on_ticket(request.user, ticket),
        "reopen_deadline": reopen_deadline(ticket),
        "is_supervisor": request.user.role == User.Role.SUPERVISOR,
        "collaborator_form": TicketCollaboratorForm(),
        "reassign_form": TicketReassignForm(initial={"assignee": ticket.assignee_id}),
    })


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
