"""Texts in the control app (decision 0133): the texts settings screen,
Resend for a text that failed or wasn't sent, and "Done" on a customer's
reply. Texts are sent by the calendar worker (messaging.outbox)."""

from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe

from core.fields import format_phone
from messaging import outbox
from messaging.models import Message, OptOut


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
        "can_send": outbox.can_send(),
        "has_webhook_secret": bool(settings.QUO_WEBHOOK_SECRET),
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
