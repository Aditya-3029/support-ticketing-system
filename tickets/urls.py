from django.urls import path

from tickets import views

urlpatterns = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("alerts/", views.sla_alert_list, name="sla-alert-list"),
    path("bulk/", views.ticket_bulk_action, name="ticket-bulk-action"),
    path("export.csv", views.ticket_csv_export, name="ticket-csv-export"),
    path("<int:ticket_id>/sla/acknowledge/", views.sla_alert_acknowledge, name="sla-alert-acknowledge"),
    path("", views.ticket_list, name="ticket-list"),
    path("new/", views.ticket_create, name="ticket-create"),
    path("<int:ticket_id>/", views.ticket_detail, name="ticket-detail"),
    path("<int:ticket_id>/edit/", views.ticket_edit, name="ticket-edit"),
    path("<int:ticket_id>/reply/", views.ticket_reply, name="ticket-reply"),
    path("<int:ticket_id>/transition/", views.ticket_transition, name="ticket-transition"),
    path("<int:ticket_id>/archive/", views.ticket_archive, name="ticket-archive"),
    path("<int:ticket_id>/restore/", views.ticket_restore, name="ticket-restore"),
    path("<int:ticket_id>/collaborators/add/", views.ticket_collaborator_add, name="ticket-collaborator-add"),
    path(
        "<int:ticket_id>/collaborators/<int:collaborator_id>/remove/",
        views.ticket_collaborator_remove,
        name="ticket-collaborator-remove",
    ),
    path("<int:ticket_id>/reassign/", views.ticket_reassign, name="ticket-reassign"),
]
