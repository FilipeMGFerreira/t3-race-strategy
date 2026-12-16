from django import forms
from .models import Membership, Workspace


class WorkspaceForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = ["name", "source", "car_number"]
        labels = {"car_number": "Car number"}

    def clean_car_number(self):
        number = self.cleaned_data["car_number"]
        if not 1 <= number <= 9999:
            raise forms.ValidationError("Enter a car number from 1 to 9999.")
        return number


class InvitationForm(forms.Form):
    role = forms.ChoiceField(choices=[(role.value, role.label) for role in (
        Membership.Role.EDITOR, Membership.Role.VIEWER
    )])
