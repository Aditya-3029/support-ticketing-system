from django.shortcuts import redirect


def home(request):
    """The dashboard replaces this redirect in a later session."""

    if request.user.is_authenticated:
        return redirect("ticket-list")
    return redirect("login")
