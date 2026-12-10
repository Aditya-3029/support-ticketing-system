from django import forms
from django.db.models import Q

from accounts.models import User
from tickets.models import Reply, Ticket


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


class TicketEditForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = (
            "subject",
            "description",
            "requester_name",
            "requester_email",
            "priority",
            "category",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 6})}

    def clean_subject(self):
        return _required_text(self.cleaned_data["subject"], "Enter a subject.")

    def clean_description(self):
        return _required_text(self.cleaned_data["description"], "Enter a description.")

    def clean_requester_name(self):
        return _required_text(self.cleaned_data["requester_name"], "Enter the requester's name.")

    def clean_requester_email(self):
        return User.objects.normalize_email(self.cleaned_data["requester_email"].strip())


class TicketReplyForm(forms.Form):
    body = forms.CharField(
        strip=False,
        widget=forms.Textarea(attrs={"rows": 5, "class": "form-control"}),
        error_messages={"required": "Enter a reply message."},
    )
    visibility = forms.ChoiceField(
        choices=Reply.Visibility.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    from_customer = forms.BooleanField(
        required=False,
        label="This message was received from the customer",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_body(self):
        return _required_text(self.cleaned_data["body"], "Enter a reply message.")

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("from_customer")
            and cleaned.get("visibility") != Reply.Visibility.CUSTOMER_VISIBLE
        ):
            self.add_error(
                "from_customer",
                "An inbound customer reply must be customer-visible.",
            )
        return cleaned


class TicketTransitionForm(forms.Form):
    to_status = forms.ChoiceField(
        choices=Ticket.Status.choices,
        widget=forms.Select(attrs={"class": "form-select w-auto"}),
    )


class TicketCollaboratorForm(forms.Form):
    collaborator = ActiveUserChoiceField(
        queryset=User.objects.none(),
        label="Agent",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["collaborator"].queryset = User.objects.filter(
            role=User.Role.AGENT,
            is_active=True,
        ).order_by("full_name", "email")


class TicketReassignForm(forms.Form):
    assignee = ActiveUserChoiceField(
        queryset=User.objects.none(),
        label="Assign to",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = User.objects.filter(
            role=User.Role.AGENT,
            is_active=True,
        ).order_by("full_name", "email")


class TicketQueueFilterForm(forms.Form):
    DASHBOARD_SCOPE_CHOICES = (
        ("", "All dashboard scopes"),
        ("open", "Dashboard: New and Open"),
        ("pending", "Dashboard: Pending"),
        ("resolved_this_week", "Dashboard: Resolved this week"),
        ("breached", "Dashboard: Currently breached"),
    )

    SORT_CHOICES = (
        ("updated", "Recently updated"),
        ("updated_asc", "Least recently updated"),
        ("created", "Newest first"),
        ("created_asc", "Oldest first"),
        ("priority", "Priority: urgent to low"),
        ("priority_asc", "Priority: low to urgent"),
        ("status", "Status: new to closed"),
        ("status_desc", "Status: closed to new"),
    )

    q = forms.CharField(
        required=False,
        max_length=200,
        label="Search",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Subject, description or requester"}),
    )
    status = forms.ChoiceField(
        required=False,
        choices=(("", "All statuses"), *Ticket.Status.choices),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    priority = forms.ChoiceField(
        required=False,
        choices=(("", "All priorities"), *Ticket.Priority.choices),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    category = forms.ChoiceField(
        required=False,
        choices=(("", "All categories"), *Ticket.Category.choices),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    assignee = ActiveUserChoiceField(
        required=False,
        queryset=User.objects.none(),
        empty_label="All assignees",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    sort = forms.ChoiceField(
        required=False,
        choices=SORT_CHOICES,
        initial="updated",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    dashboard_scope = forms.ChoiceField(
        required=False,
        choices=DASHBOARD_SCOPE_CHOICES,
        label="Dashboard metric",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = User.objects.filter(
            Q(is_active=True) | Q(assigned_tickets__isnull=False)
        ).distinct().order_by("full_name", "email")


class BulkTicketActionForm(forms.Form):
    action = forms.ChoiceField(
        choices=(
            ("reassign", "Reassign selected tickets"),
            ("close", "Close selected tickets"),
        ),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    assignee = ActiveUserChoiceField(
        queryset=User.objects.none(),
        required=False,
        label="Reassignment target",
        empty_label="Choose an active agent",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = User.objects.filter(
            role=User.Role.AGENT,
            is_active=True,
        ).order_by("full_name", "email")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("action") == "reassign" and not cleaned.get("assignee"):
            self.add_error("assignee", "Choose an active agent for reassignment.")
        return cleaned
