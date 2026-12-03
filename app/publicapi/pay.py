"""The short pay link, https://api.dixiedetail.com/pay/<code> (decision
0144), on the public door: exactly /pay/ and an 8-character code, which
Caddy and the public entrance check let through (core.middleware), and
rate-limited per visitor. Opening it makes a Stripe Checkout session for
the job's balance then and redirects to it, so the link never expires. A
paid job says "Already paid, thank you"; an unknown code gets a plain
not-found page. Nothing here names the customer or shows the job's
details beyond the amount Stripe's page shows."""

import logging

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.http import require_safe

from appointments.models import Appointment
from billing import payments, stripe
from billing.models import PayLink

from .http import ApiError, check_rate

log = logging.getLogger("publicapi")


def page(request, status, title, *lines, again_url=""):
    response = render(request, "publicapi/pay.html", {"title": title, "lines": lines, "again_url": again_url}, status=status)
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "no-referrer"
    return response


@login_not_required
@require_safe
def pay(request, code):
    from messaging.templates import business_phone

    try:
        check_rate(request, "pay")
    except ApiError:
        return page(request, 429, "Too many tries", "Please wait a few minutes and open the link again.")
    link = PayLink.objects.filter(code=code).select_related("appointment").first()
    if link is None:
        return page(request, 404, "Not found", "This payment link isn't one of ours. Check the link in your text.")
    job = link.appointment
    if request.GET.get("done"):
        payments.returned_from_paying(link)
        return page(request, 200, "Thank you", "Your payment went through. A receipt is on its way.")
    if job.status == Appointment.Status.CANCELED:
        return page(request, 410, "This link is closed", f"Call or text {business_phone()} with any questions.")
    if payments.balance(job) <= 0:
        return page(request, 200, "Already paid, thank you", "Nothing is owed on this job.")
    if request.GET.get("canceled"):
        return page(request, 200, "Not paid yet", "Nothing was charged.", again_url=payments.pay_url(link))
    try:
        url = payments.checkout_url(link)
    except stripe.StripeError as error:
        log.warning("Pay link %s: %s", link.pk, error)
        return page(request, 503, "Try again in a minute", "We couldn't open the payment page just now.",
                    f"Or call or text {business_phone()}.")
    return HttpResponseRedirect(url)
