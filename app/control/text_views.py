"""Texts in the control app (decision 0133): the texts settings screen, the
templates and their wording, Resend for a text that failed or wasn't sent,
and "Done" on a customer's reply. Texts are sent by the calendar worker
(messaging.outbox).

The control app holds neither Quo secret, so it never checks Quo itself: the
Texts screen shows what the calendar worker and the public service last
recorded (messaging.status, decision 0135)."""

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe

from core.fields import format_phone
from messaging import outbox, status, templates
from messaging.models import Message, MessageTemplate, OptOut
from staff.authorization import user_is_manager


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


@require_safe
def texts_settings(request):
    """The mode, quiet hours and the from number, from .env; changed on the
    server (docs/operations/texting-through-quo.md), shown here."""
    now = timezone.now()
    context = {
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


@require_POST
def message_handled(request, pk):
    """A customer's reply answered from Quo: off "needs you"."""
    message = get_object_or_404(Message, pk=pk, direction=Message.Direction.INBOUND)
    if message.handled_at is None:
        message.handled_at, message.handled_by = timezone.now(), request.user
        message.save(update_fields=["handled_at", "handled_by", "updated_at"])
    return back(request, redirect("home"))


# Templates (decision 0133) ---------------------------------------------------


LABELS = {
    "confirmation_request": "Confirmation request",
    "booking_confirmation": "Booking confirmation",
    "change_notice": "Change notice",
    "cancellation_notice": "Cancellation notice",
    "cancellation_notice_series": "Cancellation notice, a series",
    "help_reply": "Reply to HELP",
    "reminder": "Reminder",
    "on_my_way": "On my way",
    "payment_link": "Payment link",
    "receipt": "Receipt",
    "review_request": "Review request",
    "updated_estimate": "Updated estimate",
}
# Built in later steps of Phase 4: listed, and editable, but not sent yet.
NOT_SENT_YET = {"reminder", "on_my_way", "payment_link", "receipt", "review_request", "updated_estimate"}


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


def template_row(key, rules):
    saved = MessageTemplate.objects.filter(key=key).first()
    text = (saved.text if saved else "") or rules.default_text
    checked = templates.review(key, text) if text else None
    return {
        "key": key, "label": LABELS.get(key, key.replace("_", " ").capitalize()), "rules": rules, "text": text,
        "preview": templates.preview(key, text) if text else None, "saved": saved, "review": checked,
        "not_sent_yet": key in NOT_SENT_YET,
        "placeholders": ["{" + name + "}" for name in sorted(rules.placeholders)],
    }


@require_safe
def text_templates(request):
    rows = [template_row(key, rules) for key, rules in templates.all_rules().items()]
    return render(request, "control/text_templates.html", {"rows": rows, "is_manager": user_is_manager(request.user)})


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
               "most_parts": templates.MOST_PARTS}
    return render(request, "control/text_template.html", context)
