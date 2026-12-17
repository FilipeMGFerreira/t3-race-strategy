from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .avatars import prepare_avatar
from .models import Profile, Workspace

User = get_user_model()


class WorkspaceForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = ["name", "source", "car_number", "theme"]
        labels = {"car_number": "Car number", "theme": "Theme color"}

    def clean_car_number(self):
        number = self.cleaned_data["car_number"]
        if not 1 <= number <= 9999:
            raise forms.ValidationError("Enter a car number from 1 to 9999.")
        return number


INVITE_ROLES = (Profile.Role.ENGINEER, Profile.Role.DRIVER, Profile.Role.GUEST)


class InvitationForm(forms.Form):
    role = forms.ChoiceField(choices=[(role.value, role.label) for role in INVITE_ROLES])


class AddByRoleForm(forms.Form):
    user = forms.ModelChoiceField(queryset=User.objects.none(), label="Account")

    def __init__(self, *args, role=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.role = role

    def clean_user(self):
        user = self.cleaned_data["user"]
        profile = getattr(user, "profile", None)
        role = profile.role if profile else ""
        if self.role and role != self.role:
            raise forms.ValidationError(f"Choose a {Profile.Role(self.role).label.lower()} account.")
        if role not in {Profile.Role.ENGINEER, Profile.Role.DRIVER, Profile.Role.GUEST}:
            raise forms.ValidationError("Choose an engineer, driver, or guest account.")
        return user


class AddDriverForm(AddByRoleForm):
    driver_name = forms.CharField(max_length=80, label="Roster name")

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("role", Profile.Role.DRIVER)
        super().__init__(*args, **kwargs)

    def clean_driver_name(self):
        name = self.cleaned_data["driver_name"].strip()
        if not name:
            raise forms.ValidationError("Enter the roster name for a driver.")
        return name


# Kept for older call sites / tests that still import the name.
AddMemberForm = AddByRoleForm


class AccountRoleForm(forms.Form):
    user = forms.ModelChoiceField(queryset=User.objects.none(), label="", widget=forms.HiddenInput)
    role = forms.ChoiceField(choices=Profile.Role.choices)


class RoleAccessForm(forms.Form):
    role = forms.ChoiceField(choices=Profile.Role.choices, widget=forms.HiddenInput)
    can_edit = forms.BooleanField(required=False, label="Edit strategy")
    can_manage = forms.BooleanField(required=False, label="Manage car")
    can_create = forms.BooleanField(required=False, label="Create workspace")
    can_view_desk = forms.BooleanField(required=False, label="View desk")
    can_view_pit = forms.BooleanField(required=False, label="Pit TV")
    can_driver_area = forms.BooleanField(required=False, label="Driver area")
    can_admin = forms.BooleanField(required=False, label="Admin")
    apply_defaults = forms.BooleanField(required=False, label="Reset to defaults")


class CreateAccountForm(UserCreationForm):
    role = forms.ChoiceField(choices=Profile.Role.choices, initial=Profile.Role.GUEST)

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            Profile.ensure(user, self.cleaned_data["role"])
        return user


class AccountDetailsForm(forms.Form):
    display_name = forms.CharField(max_length=80, required=False, label="Name")
    email = forms.EmailField(required=False)
    avatar = forms.FileField(required=False, label="Avatar")
    clear_avatar = forms.BooleanField(required=False, label="Remove avatar")

    def clean_display_name(self):
        return self.cleaned_data["display_name"].strip()

    def clean_avatar(self):
        upload = self.cleaned_data.get("avatar")
        if not upload:
            return upload
        try:
            return prepare_avatar(upload)
        except ValueError as error:
            if str(error) == "size":
                raise forms.ValidationError("Avatar must be 1.5 MB or smaller.") from error
            raise forms.ValidationError("Upload a PNG, JPEG, or WebP image.") from error


class AdminPasswordForm(forms.Form):
    user = forms.ModelChoiceField(queryset=User.objects.none(), label="", widget=forms.HiddenInput)
    password1 = forms.CharField(label="New password", strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput)

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two passwords do not match.")
        elif password2 and cleaned.get("user"):
            try:
                validate_password(password2, cleaned["user"])
            except ValidationError as error:
                self.add_error("password2", error)
        return cleaned
