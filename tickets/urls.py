from django.urls import path

from tickets import views

urlpatterns = [
    path("", views.ticket_list, name="ticket-list"),
    path("new/", views.ticket_create, name="ticket-create"),
    path("<int:ticket_id>/", views.ticket_detail, name="ticket-detail"),
    path("<int:ticket_id>/edit/", views.ticket_edit, name="ticket-edit"),
    path("<int:ticket_id>/reply/", views.ticket_reply, name="ticket-reply"),
    path("<int:ticket_id>/transition/", views.ticket_transition, name="ticket-transition"),
    path("<int:ticket_id>/archive/", views.ticket_archive, name="ticket-archive"),
    path("<int:ticket_id>/restore/", views.ticket_restore, name="ticket-restore"),
]
