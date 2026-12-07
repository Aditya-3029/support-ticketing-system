from django.contrib.auth.forms import AuthenticationForm


class EmailAuthenticationForm(AuthenticationForm):
    """Django's login form calls the identifier `username`. This app uses email."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        email_field = self.fields["username"]
        email_field.label = "Email"
        email_field.widget.attrs.update({"autofocus": True, "autocomplete": "username"})
