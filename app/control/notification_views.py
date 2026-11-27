"""Push notifications in the control app (decision 0140): the Notifications
screen, where each signed-in staff member turns them on for this device,
sees and removes their devices, picks what they hear about and sends a
test. The calendar worker sends every push (notifications.notify); the
control app holds only the public VAPID key, never the private one."""

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from notifications import notify, webpush
from notifications.models import Preference, Subscription


class PreferenceForm(forms.ModelForm):
    class Meta:
        model = Preference
        fields = ["job_alerts", "bookings", "needs_you", "digest"]
        help_texts = {
            "job_alerts": "For the jobs you're assigned to: time to leave, with On my way and Directions; Arrived?; Departed?",
            "bookings": "Each booking made on the website, confirmed or not.",
            "needs_you": "Each new item on the home screen's list: a reply, a job to call and confirm, a request, a calendar problem, a text that is stuck.",
            "digest": "Today's jobs and the unconfirmed jobs in the next 48 hours.",
        }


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
    return render(request, "control/notifications.html", {
        "form": form, "sending_ok": ok, "sending": reading, "devices": devices,
        "endpoints": [device.endpoint for device in devices], "public_key": settings.VAPID_PUBLIC_KEY,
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
