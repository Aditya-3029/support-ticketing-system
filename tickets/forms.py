from django import forms

from accounts.models import User
from tickets.models import Ticket


class ActiveUserChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.full_name} ({obj.email})"


class TicketCreateForm(forms.Form):
    subject = forms.CharField(
        max_length=200,
        error_messages={"required": "Enter a subject."},
    )
    description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 6}),
        error_messages={"required": "Enter a description."},
    )
    requester_name = forms.CharField(
        max_length=200,
        label="Requester name",
        error_messages={"required": "Enter the requester's name."},
    )
    requester_email = forms.EmailField(label="Requester email")
    priority = forms.ChoiceField(choices=Ticket.Priority.choices, initial=Ticket.Priority.NORMAL)
    category = forms.ChoiceField(choices=Ticket.Category.choices)
    assignee = ActiveUserChoiceField(
        queryset=User.objects.none(),
        required=False,
        help_text="Leave blank to keep this ticket in the unassigned queue.",
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user.role == User.Role.SUPERVISOR:
            self.fields["assignee"].queryset = User.objects.filter(is_active=True).order_by(
                "full_name", "email"
            )
        else:
            del self.fields["assignee"]

    def clean_subject(self):
        return _required_text(self.cleaned_data["subject"], "Enter a subject.")

    def clean_description(self):
        return _required_text(self.cleaned_data["description"], "Enter a description.")

    def clean_requester_name(self):
        return _required_text(self.cleaned_data["requester_name"], "Enter the requester's name.")

    def clean_requester_email(self):
        return User.objects.normalize_email(self.cleaned_data["requester_email"].strip())


def _required_text(value, message):
    cleaned = value.strip()
    if not cleaned:
        raise forms.ValidationError(message)
    return cleaned
