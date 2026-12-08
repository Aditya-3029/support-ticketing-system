from django.shortcuts import redirect


def home(request):
    """Send signed-in staff to the dashboard and anonymous visitors to login."""

    if request.user.is_authenticated:
        return redirect("dashboard")
    return redirect("login")
