"""The short pay link, https://api.dixiedetail.com/pay/<code> (decision
0144), on the public door: exactly /pay/ and an 8-character code, which
Caddy and the public entrance check let through (core.middleware), and
rate-limited per visitor. Opening it makes a Stripe Checkout session for
the job's balance then and redirects to it, so the link never expires. Once
nothing is owed it redirects to the job's receipt page (publicapi.receipt,
decision 0190), and so does coming back from Stripe; until Stripe's webhook
arrives, the page says the receipt is coming and looks again by itself. An
unknown code, or a deleted gift card sale's, gets a plain not-found page. Nothing here names the customer
or shows the job's details beyond the amount Stripe's page shows."""

import logging

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_safe

from appointments.models import Appointment
from billing import payments, receipts, stripe
from billing.models import PayLink

from .http import ApiError, check_rate

log = logging.getLogger("publicapi")

# Back from Stripe before its webhook: look again this often, this many times.
REFRESH_SECONDS, MOST_REFRESHES = 5, 5


def private(response):
    """The headers of every page behind a job's code: kept by no cache or
    search engine, and its address passed to no other site."""
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "no-referrer"
    return response


def page(request, status, title, *lines, again_url="", refresh_url=""):
    return private(render(request, "publicapi/pay.html", {
        "title": title, "lines": lines, "again_url": again_url, "refresh_url": refresh_url, "refresh_seconds": REFRESH_SECONDS,
    }, status=status))


def too_many(request):
    return page(request, 429, "Too many tries", "Please wait a few minutes and open the link again.")


def refreshes(request):
    """How many times the page has refreshed itself, from its address."""
    try:
        return min(max(int(request.GET.get("refresh", "0")), 0), MOST_REFRESHES)
    except ValueError:
        return MOST_REFRESHES


def back_from_stripe(request, link):
    """The customer paid and Stripe's webhook hasn't arrived. Only the first
    look counts as their return (payments.stripe_problem)."""
    done = refreshes(request)
    if done == 0:
        payments.returned_from_paying(link)
    lines = ["Your receipt will be here in a moment."]
    if done == MOST_REFRESHES:
        # Not "open the link again": without ?done=1 it would ask for the payment.
        lines.append("Not here yet? Reload this page in a few minutes.")
    return page(request, 200, "Thank you.", *lines,
                refresh_url=f"{request.path}?done=1&refresh={done + 1}" if done < MOST_REFRESHES else "")


@login_not_required
@require_safe
def pay(request, code):
    from messaging.templates import business_phone

    try:
        check_rate(request, "pay")
    except ApiError:
        return too_many(request)
    link = PayLink.objects.filter(code=code).select_related("appointment", "gift_card_sale").first()
    if link is None:
        return page(request, 404, "Not found", "This payment link isn't one of ours. Check the link in your text.")
    back = bool(request.GET.get("done"))
    if link.gift_card_sale_id:
        # A paid gift card's page says what was bought, never the code (decision 0199).
        if link.gift_card_sale.is_paid:
            return private(HttpResponseRedirect(reverse("receipt", args=[link.code])))
        return to_stripe(request, link, back)
    job = link.appointment
    if job.status == Appointment.Status.CANCELED:
        return page(request, 410, "This link is closed", f"Call or text {business_phone()} with any questions.")
    if payments.balance(job) <= 0 or (back and payments.checkout_arrived(link)):
        if receipts.exists(job):
            return private(HttpResponseRedirect(reverse("receipt", args=[link.code])))
        # Paid only by imported payments, or a gift: there is no receipt.
        return page(request, 200, "Nothing to pay", "Nothing is owed on this job.")
    return to_stripe(request, link, back)


def to_stripe(request, link, back):
    """What is owed: on to Stripe's page, or the page after coming back from it."""
    from messaging.templates import business_phone

    if back:
        return back_from_stripe(request, link)
    if request.GET.get("canceled"):
        return page(request, 200, "Not paid yet", "Nothing was charged.", again_url=payments.pay_url(link))
    try:
        url = payments.checkout_url(link)
    except stripe.StripeError as error:
        log.warning("Pay link %s: %s", link.pk, error)
        return page(request, 503, "Try again in a minute", "We couldn't open the payment page just now.",
                    f"Or call or text {business_phone()}.")
    return HttpResponseRedirect(url)
