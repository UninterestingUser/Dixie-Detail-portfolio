"""Texts in the control app (decision 0133): the texts settings screen, the
templates and their wording, the switches for the replies to the carrier's
keywords (decision 0162), Resend for a text that failed or wasn't sent,
and "Done" on a customer's reply. Texts are sent by the calendar worker
(messaging.outbox).

The control app holds neither Quo secret, so it never checks Quo itself: the
Texts screen shows what the calendar worker and the public service last
recorded (messaging.status, decision 0135)."""

import datetime

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.fields import format_phone
from messaging import outbox, scheduled, status, templates
from messaging.models import Message, MessageTemplate, OptOut, PreparationNote, TextSchedule
from staff.authorization import user_is_manager

from .customer_view import customer_part


def back(request, default):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return default


MODE_WORDS = {
    "off": "Off: no text is sent to anyone.",
    "test": "Test: texts go only to the numbers on the test list.",
    "live": "Live: texts go to every customer who passes the checks.",
}


def as_switches(form):
    """Each yes-or-no field as a switch, named for a screen reader."""
    for field in form.fields.values():
        if isinstance(field, forms.BooleanField):
            field.widget.attrs.update({"class": "switch", "role": "switch", "aria-label": field.label})


class TextScheduleForm(forms.ModelForm):
    """The scheduled texts' switches and timing (decision 0136)."""

    class Meta:
        model = TextSchedule
        fields = ["reminder_on", "reminder_time", "advance_on", "advance_days_before", "advance_min_lead_days", "review_on", "review_delay_minutes", "review_quiet_hours_time", "review_once_in_days",
                  "on_my_way_names_staff"]
        # A short name and a few words under it (decision 0183), in place of the models' longer help.
        labels = {
            "reminder_on": "Reminder", "reminder_time": "Time",
            "advance_on": "Advance reminder", "advance_days_before": "Days before", "advance_min_lead_days": "Booked at least",
            "review_on": "Review request", "review_delay_minutes": "Send after", "review_quiet_hours_time": "In quiet hours",
            "review_once_in_days": "Once per",
            "on_my_way_names_staff": "Name on “On my way”",
        }
        help_texts = {
            "reminder_time": "The evening before, outside quiet hours",
            "advance_days_before": "Sent at the reminder’s time",
            "advance_min_lead_days": "Days ahead, to get one",
            "review_delay_minutes": "Minutes after the job is completed",
            "review_quiet_hours_time": "Waits until this time",
            "review_once_in_days": "Days, for each customer",
            "on_my_way_names_staff": "",
        }
        widgets = {
            "reminder_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "review_quiet_hours_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        as_switches(self)

    def wrong(self):
        """The scheduled texts whose closed line holds a mistake."""
        return {name for name in ("reminder", "advance", "review") if any(field.startswith(name) for field in self.errors)}

    def outside_quiet_hours(self, name):
        moment = self.cleaned_data[name]
        if moment is not None and outbox.in_quiet_hours(timezone.make_aware(datetime.datetime.combine(timezone.localdate(), moment))):
            start, end = outbox.quiet_hours()
            raise forms.ValidationError(f"Pick a time outside quiet hours, {start:%-I:%M %p} to {end:%-I:%M %p}.")
        return moment

    def clean_reminder_time(self):
        return self.outside_quiet_hours("reminder_time")

    def clean_review_quiet_hours_time(self):
        return self.outside_quiet_hours("review_quiet_hours_time")


class KeywordRepliesForm(forms.ModelForm):
    """The switches for the system's replies to HELP and START (decision
    0162), off by default: the carrier already answers both."""

    class Meta:
        model = TextSchedule
        fields = ["help_reply_on", "opt_in_reply_on"]
        labels = {"help_reply_on": "Reply to HELP", "opt_in_reply_on": "Reply to START"}
        help_texts = {"help_reply_on": "", "opt_in_reply_on": ""}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        as_switches(self)


# Which form a POST to the Texts screen is for, by its "form" field.
FORMS = {
    "schedule": (TextScheduleForm, "Saved. The scheduler uses the new settings from its next run, within 5 minutes.", "#timing"),
    "keywords": (KeywordRepliesForm, "Saved. Keywords texted from now on use the new settings.", "#keyword-replies"),
}


@require_http_methods(["GET", "HEAD", "POST"])
def texts_settings(request):
    """The mode, quiet hours and the from number, from .env; changed on the
    server (docs/operations/texting-through-quo.md), shown here. The
    scheduled texts' switches and timing, and the switches for the replies
    to the carrier's keywords, are changed here, by managers."""
    schedule = TextSchedule.get()
    is_manager = user_is_manager(request.user)
    posted = request.POST.get("form", "schedule") if request.method == "POST" else ""
    if posted not in FORMS:
        posted = "schedule"
    forms_shown = {name: form_class(request.POST if request.method == "POST" and name == posted else None, instance=schedule)
                   for name, (form_class, _, _) in FORMS.items()}
    if request.method == "POST":
        if not is_manager:
            messages.error(request, "Only a manager can change these settings.")
            return redirect("texts-settings")
        form, saved_words, anchor = forms_shown[posted], FORMS[posted][1], FORMS[posted][2]
        if form.is_valid():
            if form.has_changed():
                saved = form.save(commit=False)
                saved._change_reason = "Changed in the control app"
                saved.save()
                messages.success(request, saved_words)
            return redirect(reverse("texts-settings") + anchor)
    now = timezone.now()
    context = {
        "schedule": schedule, "schedule_form": forms_shown["schedule"], "keywords_form": forms_shown["keywords"],
        "wrong": forms_shown["schedule"].wrong(), "is_manager": is_manager,
        "schedule_history": list(schedule.history.select_related("history_user").order_by("-history_date")[:10]),
        "review_url": settings.GOOGLE_REVIEW_URL,
        "mode": settings.TEXTS_MODE,
        "mode_words": MODE_WORDS[settings.TEXTS_MODE],
        "quiet_start": outbox.parse_time(settings.TEXTS_QUIET_START),
        "quiet_end": outbox.parse_time(settings.TEXTS_QUIET_END),
        "in_quiet_hours": outbox.in_quiet_hours(now),
        "from_number": format_phone(settings.QUO_FROM_NUMBER),
        "test_numbers": [format_phone(number) for number in settings.TEST_PHONE_NUMBERS],
        "sending": status.sending(now),
        "webhook": status.webhook(now),
        "queued": Message.objects.filter(direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED).count(),
        "stuck": outbox.stuck(now).count(),
        "opted_out": OptOut.objects.filter(active=True).count(),
        "recent": Message.objects.select_related("customer", "appointment").order_by("-created_at")[:25],
        # Each text's wording and the preparation notes, one tap from here (docs/guides/control-app-ui.md).
        "rows": [template_row(key, rules) for key, rules in templates.all_rules().items()],
        "notes": [note_row(key, rules) for key, rules in templates.note_rules().items()],
    }
    return render(request, "control/texts_settings.html", context)


@require_POST
def message_resend(request, pk):
    message = get_object_or_404(Message, pk=pk)
    try:
        outbox.resend(message)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Queued again. The checks run again before it goes.")
    return back(request, redirect("appointment", pk=message.appointment_id) if message.appointment_id else redirect("texts-settings"))


TEXT_KINDS = (Message.Kind.REPLY, Message.Kind.OPT_OUT, Message.Kind.OPT_IN, Message.Kind.HELP, Message.Kind.CONSENT_YES)


@require_safe
def alert_text(request, pk):
    """A customer's text on Alerts, in full: who, the text, their next
    appointment, Open in Quo, the call and text buttons, and Done."""
    from . import action_items
    from .request_views import contact_links

    message = get_object_or_404(Message.objects.select_related("customer", "handled_by"), pk=pk,
                                direction=Message.Direction.INBOUND, kind__in=list(TEXT_KINDS))
    customer = message.customer
    title, detail = {
        Message.Kind.REPLY: lambda: ("Customer replied", ""),
        Message.Kind.OPT_OUT: lambda: (action_items.stop_title(message), action_items.stop_detail(message)),
        Message.Kind.OPT_IN: lambda: (action_items.start_title(message), action_items.START_DETAIL),
        Message.Kind.HELP: lambda: ("Replied HELP", action_items.HELP_DETAIL),
        Message.Kind.CONSENT_YES: lambda: (action_items.CONSENT_YES_TITLE, action_items.CONSENT_YES_DETAIL),
    }[message.kind]()
    return render(request, "control/alert_text.html", {
        "message": message, "title": title, "customer": customer, "detail": detail,
        "who": customer or f"Unknown number {format_phone(message.phone)}",
        "next_job": action_items.next_appointment(customer),
        "record_consent": action_items.consent_yes_url(message) if message.kind == Message.Kind.CONSENT_YES and customer else "",
        "contact": contact_links(customer) if customer else {"phone": message.phone, "number": format_phone(message.phone), "body": "", "can_text": False},
    })


@require_POST
def message_handled(request, pk):
    """A customer's text answered or followed up: off Alerts."""
    message = get_object_or_404(Message, pk=pk, direction=Message.Direction.INBOUND)
    if message.handled_at is None:
        message.handled_at, message.handled_by = timezone.now(), request.user
        message.save(update_fields=["handled_at", "handled_by", "updated_at"])
    return back(request, redirect("alerts"))


# Templates (decision 0133) ---------------------------------------------------


LABELS = {
    "confirmation_request": "Confirmation request",
    "booking_confirmation": "Booking confirmation",
    "change_notice": "Change notice",
    "cancellation_notice": "Cancellation notice",
    "cancellation_notice_series": "Cancellation notice, a series",
    "help_reply": "Reply to HELP",
    "opt_in_reply": "Reply to START",
    "reminder": "Reminder",
    "advance_reminder": "Advance reminder",
    "on_my_way": "On my way",
    "on_my_way_no_name": "On my way, without a name",
    "payment_link": "Payment link",
    "receipt": "Receipt",
    "review_request": "Review request",
    "updated_estimate": "Updated estimate",
}
# Listed, and editable, but not sent yet (payment links and receipts are sent since decision 0144).
NOT_SENT_YET = {"updated_estimate"}


class TemplateForm(forms.Form):
    text = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), max_length=1000, label="Wording")

    def __init__(self, *args, key, **kwargs):
        super().__init__(*args, **kwargs)
        self.key = key

    def clean_text(self):
        # Curly quotes, apostrophes and dashes are made plain here, before
        # the checks, so the parts are counted as the text will be sent.
        self.review = templates.review(self.key, self.cleaned_data["text"])
        if self.review.problems:
            raise forms.ValidationError(self.review.problems)
        return self.review.text


# The replies with an on/off switch on the Texts screen (decision 0162).
SWITCHED = {"help_reply": "help_reply_on", "opt_in_reply": "opt_in_reply_on"}


def template_row(key, rules):
    saved = MessageTemplate.objects.filter(key=key).first()
    switch = getattr(TextSchedule.get(), SWITCHED[key]) if key in SWITCHED else None
    text = (saved.text if saved else "") or rules.default_text
    checked = templates.review(key, text) if text else None
    return {
        "key": key, "label": LABELS.get(key, key.replace("_", " ").capitalize()), "rules": rules, "text": text,
        "preview": templates.preview(key, text) if text else None, "saved": saved, "review": checked,
        "not_sent_yet": key in NOT_SENT_YET, "switched": key in SWITCHED, "on": switch,
        "placeholders": ["{" + name + "}" for name in sorted(rules.placeholders)],
    }


@require_safe
def text_templates(request):
    """The old Text wording screen's address: its list is on the Texts screen now."""
    return redirect(reverse("texts-settings") + "#wording")


def text_template(request, key):
    """One text's wording: a preview with sample details, the checks before
    saving, and its change history. Saving is for managers."""
    try:
        rules = templates.rules_for(key)
    except templates.TemplateError:
        raise Http404 from None
    row = template_row(key, rules)
    is_manager = user_is_manager(request.user)
    form = TemplateForm(request.POST or None, key=key, initial={"text": row["text"]})
    checked = row["review"]
    if request.method == "POST":
        if not is_manager:
            messages.error(request, "Only a manager can change a text's wording.")
            return redirect("text-template", key=key)
        valid = form.is_valid()
        checked = getattr(form, "review", None)
        if valid and request.POST.get("action") == "save":
            text = form.cleaned_data["text"]
            saved, _ = MessageTemplate.objects.get_or_create(key=key, defaults={"text": text})
            if saved.text != text:
                saved.text = text
                saved._change_reason = "Wording changed in the control app"
                saved.save()
            made_plain = "; ".join(f"{count} {name}{'s' if count != 1 else ''} made plain" for _, name, _, count in checked.changes)
            messages.success(request, f"Saved. {row['label']} texts queued from now on use this wording."
                             + (f" {made_plain.capitalize()}." if made_plain else ""))
            for warning in checked.warnings:
                messages.warning(request, warning)
            return redirect("text-template", key=key)
        if valid:
            # Preview: the box shows the wording as it would be saved.
            form = TemplateForm(key=key, initial={"text": checked.text})
    history = list(row["saved"].history.select_related("history_user").order_by("-history_date")[:10]) if row["saved"] else []
    context = {"row": row, "form": form, "review": checked, "history": history, "is_manager": is_manager,
               "most_parts": templates.MOST_PARTS, "stop_line": templates.STOP_LINE}
    return render(request, "control/text_template.html", context)


# Preparation notes (decision 0136) -----------------------------------------


class NoteForm(forms.Form):
    text = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), max_length=500, required=False, label="Note")

    def __init__(self, *args, key, **kwargs):
        super().__init__(*args, **kwargs)
        self.key = key

    def clean_text(self):
        self.review = templates.review_note(self.key, self.cleaned_data["text"])
        if self.review.problems:
            raise forms.ValidationError(self.review.problems)
        return self.review.text


def note_row(key, rules):
    saved = PreparationNote.objects.filter(key=key).first()
    text = saved.text if saved else rules.default_text
    return {
        "key": key, "label": rules.label, "rules": rules, "text": text, "saved": saved,
        "is_starting": text == rules.default_text and bool(text),
        "review": templates.review_note(key, text),
    }


def preparation_note(request, key):
    """One preparation note: the whole reminder previewed with it, the
    checks before saving, and its change history. Saving is for managers."""
    rules = templates.note_rules().get(key)
    if rules is None:
        raise Http404
    row = note_row(key, rules)
    is_manager = user_is_manager(request.user)
    form = NoteForm(request.POST or None, key=key, initial={"text": row["text"]})
    checked = row["review"]
    if request.method == "POST":
        if not is_manager:
            messages.error(request, "Only a manager can change a preparation note.")
            return redirect("preparation-note", key=key)
        valid = form.is_valid()
        checked = getattr(form, "review", checked)
        if valid and request.POST.get("action") == "save":
            text = form.cleaned_data["text"]
            saved, created = PreparationNote.objects.get_or_create(key=key, defaults={"text": text})
            if not created and saved.text != text:
                saved.text = text
                saved._change_reason = "Note changed in the control app"
                saved.save()
            made_plain = "; ".join(f"{count} {name}{'s' if count != 1 else ''} made plain" for _, name, _, count in checked.changes)
            messages.success(request, "Saved. Reminders queued from now on give this note." + (f" {made_plain.capitalize()}." if made_plain else ""))
            for warning in checked.warnings:
                messages.warning(request, warning)
            return redirect("preparation-note", key=key)
        if valid:
            form = NoteForm(key=key, initial={"text": checked.text})
    history = list(row["saved"].history.select_related("history_user").order_by("-history_date")[:10]) if row["saved"] else []
    context = {"row": row, "form": form, "review": checked, "history": history, "is_manager": is_manager,
               "most_parts": templates.MOST_PARTS}
    return render(request, "control/preparation_note.html", context)


@require_POST
def appointment_review_switch(request, pk):
    """"Request Google review" on a job, managers only (decisions 0136 and
    0163). Unchecking it stops a review request already queued. Locked
    while the customer's own switch is off or the 90 days aren't up."""
    from appointments.models import Appointment

    job = get_object_or_404(Appointment.objects.select_related("customer"), pk=pk)
    back = reverse("appointment", args=[pk]) + "#texts"
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can change \"Ask for a review\".")
        return redirect(back)
    if scheduled.review_box(job)["locked"]:
        messages.error(request, "This job's review request can't be changed: " + scheduled.review_box(job)["text"])
        return redirect(back)
    off = request.POST.get("request_google_review") != "on"
    if job.no_review_request != off:
        job.no_review_request = off
        job._change_reason = "Request Google review: " + ("off" if off else "on")
        job.save(update_fields=["no_review_request"])
    if off:
        stopped = scheduled.stop_review_request(job)
        messages.success(request, "No review request for this job." + (" The one queued won't be sent." if stopped else ""))
    else:
        messages.success(request, "A review request can be sent for this job.")
    return redirect(back)


@require_POST
def customer_review_switch(request, pk):
    """The customer's "Request Google review", managers only (decision
    0163). Off: none of their jobs gets a review request, and any queued
    isn't sent."""
    from customers.models import Customer

    customer = get_object_or_404(Customer, pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can change \"Request Google review\".")
        return customer_part(pk, "texts")
    on = request.POST.get("request_google_review") == "on"
    if customer.request_google_review != on:
        customer.request_google_review = on
        customer._change_reason = "Request Google review: " + ("on" if on else "off")
        customer.save(update_fields=["request_google_review"])
    if on:
        messages.success(request, "Review requests can be sent to this customer again, at most one in 90 days.")
    else:
        stopped = scheduled.stop_customer_review_requests(customer)
        messages.success(request, "No more review requests for this customer." + (" The one queued won't be sent." if stopped else ""))
    return customer_part(pk, "texts")
