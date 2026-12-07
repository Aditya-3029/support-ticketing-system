from django.contrib import admin

from accounts.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    """Inspection only. Create users with the seed command or createsuperuser.

    The add form is disabled so a password cannot be stored unhashed.
    """

    list_display = ("email", "full_name", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active")
    search_fields = ("email", "full_name")
    readonly_fields = ("password", "created_at", "last_login")
    fields = ("email", "full_name", "role", "is_active", "is_staff", "password", "created_at", "last_login")

    def has_add_permission(self, request):
        return False
