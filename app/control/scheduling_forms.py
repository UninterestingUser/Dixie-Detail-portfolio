"""Forms for the scheduling settings screen."""

import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from scheduling.models import CONTROL_APP, WEBSITE, DateException, SchedulingSettings, window_spans, window_text

# The two scheduling windows (decision 0172): (amount field, unit field, channel).
WINDOWS = [("website_window", "website_window_unit", WEBSITE), ("control_app_window", "control_app_window_unit", CONTROL_APP)]
POLICY_FIELDS = ["lead_time", "lead_time_unit", "website_window", "website_window_unit", "control_app_window", "control_app_window_unit"]


def time_input():
    return forms.TimeInput(format="%H:%M", attrs={"type": "time"})


def half_hour_choices():
    """Every half hour of the day, as ("08:30", "8:30 AM")."""
    return [("", "Pick a time")] + [
        (f"{minutes // 60:02d}:{minutes % 60:02d}", datetime.time(minutes // 60, minutes % 60).strftime("%-I:%M %p"))
        for minutes in range(0, 24 * 60, 30)
    ]


class HalfHourField(forms.TypedChoiceField):
    """A time picked from every half hour of the day. A stored time off the
    half hour is offered too, so it shows as it is."""

    def __init__(self, **kwargs):
        super().__init__(choices=half_hour_choices(), coerce=datetime.time.fromisoformat, empty_value=None, required=False, **kwargs)

    def prepare_value(self, value):
        return value.strftime("%H:%M") if isinstance(value, datetime.time) else value

    def keep(self, value):
        """Offer a stored time that isn't on the half hour."""
        if isinstance(value, datetime.time) and value.minute % 30:
            text = value.strftime("%H:%M")
            blank, *times = self.choices
            self.choices = [blank, *sorted([*times, (text, value.strftime("%-I:%M %p"))])]


def check_hours(form, cleaned, needed):
    """Open before Close, and the Latest start from Open to before Close."""
    opens, closes, latest = cleaned.get("opens_at"), cleaned.get("closes_at"), cleaned.get("latest_start")
    if not needed:
        return
    if opens is None or closes is None:
        form.add_error("closes_at", "Pick the Open and Close times.")
    elif opens >= closes:
        form.add_error("closes_at", "Close comes after Open.")
    if latest is None:
        form.add_error("latest_start", "Pick the latest start.")
    elif opens and closes and not opens <= latest < closes:
        form.add_error("latest_start", "The latest start is from the Open time to before Close.")


def reach(window):
    return "reaches" if window[0] == 1 else "reach"


class SchedulingSettingsForm(forms.ModelForm):
    class Meta:
        model = SchedulingSettings
        fields = [
            *POLICY_FIELDS,
            "setup_minutes_one_person", "breakdown_minutes_one_person", "time_on_site_rounding_minutes",
            "minimum_gap_minutes", "round_start_up_to_minutes",
            "time_off_buffer_minutes", "time_off_check_minutes", "stale_copy_warning_minutes",
            "leave_buffer_minutes", "drive_refresh_time", "drive_change_note_minutes", "default_staff",
            "unconfirmed_per_number", "unconfirmed_new_customers", "unconfirmed_banner_hours",
        ]
        # Digits only: a number keypad, and nothing but digits accepted.
        digits = {"inputmode": "numeric", "pattern": "[0-9]*"}
        widgets = {
            "drive_refresh_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "lead_time": forms.TextInput(attrs=digits),
            "website_window": forms.TextInput(attrs=digits),
            "control_app_window": forms.TextInput(attrs=digits),
        }
        # Short labels in sentence case (docs/guides/control-app-ui.md); the help text says more.
        labels = {
            "lead_time": "Lead time",
            "lead_time_unit": "Lead time in",
            "website_window": "Website scheduling window",
            "website_window_unit": "Website scheduling window in",
            "control_app_window": "Control app scheduling window",
            "control_app_window_unit": "Control app scheduling window in",
            "setup_minutes_one_person": "Total setup time",
            "breakdown_minutes_one_person": "Total breakdown time",
            "time_on_site_rounding_minutes": "Round time on site to",
            "minimum_gap_minutes": "Minimum buffer between jobs",
            "round_start_up_to_minutes": "Round a later start up to",
            "time_off_buffer_minutes": "Buffer around Time Off, minutes",
            "time_off_check_minutes": "Check Time Off every, minutes",
            "stale_copy_warning_minutes": "Warn when the Time Off copy is older than, minutes",
            "leave_buffer_minutes": "Extra time before leaving, minutes",
            "drive_refresh_time": "Measure today's drives again at",
            "drive_change_note_minutes": "Note a drive that changes by more than, minutes",
            "default_staff": "Default staff",
            "unconfirmed_per_number": "Unconfirmed bookings per new number",
            "unconfirmed_new_customers": "Unconfirmed bookings from new customers",
            "unconfirmed_banner_hours": "Show unconfirmed jobs starting within, hours",
        }
        help_texts = {
            "website_window": "How far ahead can a customer book on dixiedetail.com? A month is the same date that many months ahead.",
            "control_app_window": (
                "How far ahead can a job be booked in the control app? At least as far as the website. "
                "A manager can still book past it, with a reason."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from staff.models import StaffMember

        self.fields["default_staff"].queryset = StaffMember.objects.filter(active=True).order_by("name")
        self.fields["default_staff"].empty_label = "Nobody: assign the only qualified person, or leave it to you"
        for name in ("lead_time", "website_window", "control_app_window"):
            self.fields[name].error_messages["invalid"] = "Enter digits only, such as 2."

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("time_on_site_rounding_minutes") == 0:
            self.add_error("time_on_site_rounding_minutes", "Pick a step.")
        for amount, _, _ in WINDOWS:
            if cleaned.get(amount) == 0:
                self.add_error(amount, "The window is at least 1.")
        if self.errors:
            return cleaned
        # Each window must reach past the lead time.
        policies = SchedulingSettings(**{name: cleaned[name] for name in POLICY_FIELDS})
        now = timezone.now()
        for amount, _, channel in WINDOWS:
            if policies.last_bookable_date(timezone.localdate(now), channel) < policies.first_bookable_date(now):
                self.add_error(amount, "The window ends before the lead time allows a booking.")
        if not self.errors:
            self.check_control_app_reaches_the_website(cleaned)
        return cleaned

    def check_control_app_reaches_the_website(self, cleaned):
        """The control app's window reaches at least as far as the website's,
        from every date: in the same unit, at least the same number; in days
        against months, a month count's shortest reach against the longest."""
        website = (cleaned["website_window"], cleaned["website_window_unit"])
        control = (cleaned["control_app_window"], cleaned["control_app_window_unit"])
        fewest, most = window_spans(*control)[0], window_spans(*website)[1]
        mixed = website[1] != control[1]
        if (fewest < most) if mixed else (control[0] < website[0]):
            message = f"The control app window can't be shorter than the website window, {window_text(*website)}."
            months = SchedulingSettings.WindowUnit.MONTHS
            if mixed and control[1] == months:
                message += f" From some dates {window_text(*control)} {reach(control)} only {fewest} days ahead."
            elif mixed and website[1] == months:
                message += f" From some dates the website's {window_text(*website)} {reach(website)} {most} days ahead."
            self.add_error("control_app_window", message)


class WeekdayForm(forms.Form):
    """One day of the business hours: open or closed, Open, Close and the
    Latest start, each picked from every half hour."""

    is_open = forms.BooleanField(required=False, label="Open")
    opens_at = HalfHourField(label="Open")
    closes_at = HalfHourField(label="Close")
    latest_start = HalfHourField(label="Latest start")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        is_open = self["is_open"].value()
        for name in ("opens_at", "closes_at", "latest_start"):
            self.fields[name].keep(self.initial.get(name))
            # A closed day's times are grayed out (app.js turns them on with the day).
            if not is_open:
                self.fields[name].widget.attrs["disabled"] = True
        self.fields["latest_start"].widget.attrs["aria-describedby"] = "latest-start-help"

    def clean(self):
        cleaned = super().clean()
        check_hours(self, cleaned, cleaned.get("is_open"))
        return cleaned


class DateExceptionForm(forms.ModelForm):
    opens_at = HalfHourField(label="Open")
    closes_at = HalfHourField(label="Close")
    latest_start = HalfHourField(label="Latest start")

    class Meta:
        model = DateException
        fields = ["date", "kind", "opens_at", "closes_at", "latest_start", "reason"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}
        help_texts = {"reason": "Shown on Check availability, such as Thanksgiving."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["latest_start"].help_text = "For different hours: the first job starts every half hour from Open to this time."

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date < timezone.localdate():
            raise ValidationError("Pick today or a later date.")
        return date

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("kind") == DateException.Kind.HOURS:
            check_hours(self, cleaned, True)
        else:
            cleaned["opens_at"] = cleaned["closes_at"] = cleaned["latest_start"] = None
        return cleaned
