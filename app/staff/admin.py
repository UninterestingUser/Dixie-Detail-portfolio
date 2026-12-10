"""Staff members and control app accounts in the Django admin. Every other
model gets the plain screens of dixie.admin.register_all."""

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from simple_history.admin import SimpleHistoryAdmin

from .accounts import link, without_account
from .models import StaffMember


class StaffMemberForm(forms.ModelForm):
    """The account link changes only when the person saving changed it. The
    form carries the link it was opened with, so a page left open since
    before a link was made doesn't clear it (decision 0166)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "user" in self.fields:
            self.fields["user"].show_hidden_initial = True

    def clean(self):
        data = super().clean()
        if self.instance.pk and "user" in data and "user" not in self.changed_data:
            data["user"] = self.instance.user
        return data


@admin.register(StaffMember)
class StaffMemberAdmin(SimpleHistoryAdmin):
    form = StaffMemberForm
    list_display = ("name", "role", "user", "active")

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "user":
            # The red X by the list deletes the account; it doesn't clear the choice.
            field.widget.can_delete_related = False
        return field


NOT_STAFF = "none"


def staff_options():
    return [("", "Choose one"), (NOT_STAFF, "None: not a staff member"), *((str(member.pk), member.name) for member in without_account())]


class AccountCreationForm(AdminUserCreationForm):
    staff = forms.ChoiceField(
        label="Staff member", choices=staff_options,
        help_text="Whose account this is. Their job alerts go to it. Only active staff without an account are listed.",
    )


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class AccountAdmin(UserAdmin):
    """Control app accounts. Adding one asks whose it is (decision 0166)."""

    add_form = AccountCreationForm
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("username", "staff", "usable_password", "password1", "password2")}),)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change and form.cleaned_data["staff"] != NOT_STAFF:
            link(without_account().get(pk=form.cleaned_data["staff"]), obj)
