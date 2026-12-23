"""Push notifications in the control app (decisions 0140 and 0148): the
Notifications screen, where each signed-in staff member turns them on for
this device, sees and removes their devices, picks what they hear about,
sends a test and sees their last pushes and the ones not sent, with why.
The calendar worker sends every push (notifications.notify); the control
app holds only the public VAPID key, never the private one."""

import datetime

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from notifications import notify, webpush
from notifications.models import Preference, Subscription

# The settings in the order the screen lists them.
ORDER = ["bookings", "changes", "action_items", "digest", "job_alerts", "texts"]


class PreferenceForm(forms.ModelForm):
    digest_time = forms.TypedChoiceField(
        label="Morning digest time", required=False, coerce=datetime.time.fromisoformat, empty_value=None,
        choices=[(time.isoformat(), notify.time_text(time)) for time in notify.DIGEST_TIMES],
    )

    class Meta:
        model = Preference
        fields = [*ORDER, "digest_time"]
        help_texts = {
            "bookings": "New appointments booked and assigned to me.",
            "changes": "Changes to jobs assigned to me. Includes service changes, date/time changes and cancellations.",
            "action_items": "Each new item on Alerts: jobs to confirm, customer requests and texts, customer matches, payments and system problems.",
            "digest": "Today's jobs, the unconfirmed jobs in the next 48 hours and how many alerts are open.",
            "job_alerts": "Alerts for jobs assigned to you: time to leave, arrived, completed.",
            "texts": "Notify me in the app of new text messages from customers, independent of this phone's native text notifications.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["digest"].widget.attrs["data-enables"] = "id_digest_time"
        self.fields["digest_time"].widget.attrs["aria-label"] = "Morning digest time"
        if not self["digest"].value():
            self.fields["digest_time"].widget.attrs["disabled"] = True

    def clean_digest_time(self):
        # Grayed out (the digest off), the time isn't posted: keep the one set.
        return self.cleaned_data["digest_time"] or self.instance.digest_time


def device_name(user_agent):
    """Such as "Chrome on Android", from the browser's User-Agent."""
    browser = next((name for mark, name in (
        ("Edg/", "Edge"), ("SamsungBrowser/", "Samsung Internet"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
    ) if mark in user_agent), "A browser")
    system = next((name for mark, name in (
        ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("CrOS", "ChromeOS"), ("Windows", "Windows"),
        ("Macintosh", "Mac"), ("Linux", "Linux"),
    ) if mark in user_agent), "")
    return f"{browser} on {system}" if system else browser


@require_http_methods(["GET", "HEAD", "POST"])
def notifications(request):
    preference = Preference.of(request.user)
    form = PreferenceForm(request.POST or None, instance=preference)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved what you're notified of.")
        return redirect("notifications")
    ok, reading = notify.reading()
    devices = list(Subscription.objects.filter(user=request.user))
    pushes, skipped = notify.recent(request.user)
    return render(request, "control/notifications.html", {
        "form": form, "settings": [form[name] for name in ORDER], "sending_ok": ok, "sending": reading, "devices": devices,
        "endpoints": [device.endpoint for device in devices], "public_key": settings.VAPID_PUBLIC_KEY,
        "pushes": pushes, "skipped": skipped, "shown": notify.SHOWN,
    })


@require_POST
def notification_subscribe(request):
    """This device's browser subscribed: keep it for this person. A device
    another person had turned on becomes this person's."""
    endpoint, p256dh, auth = (request.POST.get(name, "").strip() for name in ("endpoint", "p256dh", "auth"))
    if not settings.VAPID_PUBLIC_KEY:
        return HttpResponseBadRequest("Notifications aren't set up on the server.")
    if not webpush.allowed_endpoint(endpoint) or len(endpoint) > 1000:
        return HttpResponseBadRequest("Not a push service this app sends to.")
    try:
        webpush.browser_key(p256dh)
        if len(webpush.b64decode(auth)) != 16:
            raise ValueError("auth")
    except ValueError:
        return HttpResponseBadRequest("The browser's keys aren't in the expected form.")
    Subscription.objects.update_or_create(endpoint=endpoint, defaults={
        "user": request.user, "p256dh": p256dh, "auth": auth, "device": device_name(request.headers.get("User-Agent", ""))[:60],
        "last_error": "", "last_error_at": None,
    })
    return HttpResponse(status=204)


@require_POST
def notification_unsubscribe(request):
    """Turned off on this device."""
    Subscription.objects.filter(user=request.user, endpoint=request.POST.get("endpoint", "")).delete()
    return HttpResponse(status=204)


@require_POST
def notification_device_remove(request, pk):
    get_object_or_404(Subscription, pk=pk, user=request.user).delete()
    messages.success(request, "Removed. That device gets no more notifications until it is turned on again there.")
    return redirect("notifications")


@require_POST
def notification_test(request):
    count = Subscription.objects.filter(user=request.user).count()
    if not count:
        messages.error(request, "Turn notifications on for a device first.")
        return redirect("notifications")
    notify.queue_test(request.user)
    messages.success(request, f"A test notification goes to your {count} device{'' if count == 1 else 's'} within a few seconds.")
    return redirect("notifications")
