from django.contrib import admin

from tickets.models import Reply, SlaCycle, Ticket, TicketEvent


class ReadOnlyAdmin(admin.ModelAdmin):
    """Inspect seed data without a second way to change tickets."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Ticket)
class TicketAdmin(ReadOnlyAdmin):
    list_display = ("id", "subject", "status", "priority", "assignee", "archived_at")
    list_filter = ("status", "priority", "category")
    search_fields = ("subject", "requester_email")


@admin.register(SlaCycle)
class SlaCycleAdmin(ReadOnlyAdmin):
    list_display = ("id", "ticket", "cycle_number", "started_at", "ended_at")


@admin.register(Reply)
class ReplyAdmin(ReadOnlyAdmin):
    list_display = ("id", "ticket", "author", "visibility", "from_customer", "created_at")


@admin.register(TicketEvent)
class TicketEventAdmin(ReadOnlyAdmin):
    list_display = ("id", "ticket", "event_type", "actor", "created_at")
