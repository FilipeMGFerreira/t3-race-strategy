from django import forms
from .models import Membership, Workspace


class WorkspaceForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = ["name", "source"]


class InvitationForm(forms.Form):
    role = forms.ChoiceField(choices=[(role.value, role.label) for role in (
        Membership.Role.EDITOR, Membership.Role.VIEWER
    )])
