"""The receipt page, https://api.dixiedetail.com/receipt/<code> (decision
0190), on the public door with the code, the rate limit and the headers of
the job's pay link (publicapi.pay). It shows the job as it stands now, and
is its invoice too. What it leaves out is in billing.receipts. An unknown
code and a job with no receipt get the same plain not-found page."""

from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render
from django.views.decorators.http import require_safe

from billing import payments, receipts
from billing.models import PayLink

from .http import ApiError, check_rate
from .pay import page, private, too_many


@login_not_required
@require_safe
def receipt(request, code):
    try:
        check_rate(request, "pay")
    except ApiError:
        return too_many(request)
    link = PayLink.objects.filter(code=code).select_related(
        "appointment__customer", "appointment__service_address", "appointment__vehicle").first()
    if link is None or not receipts.exists(link.appointment):
        return page(request, 404, "Not found", "This receipt link isn't one of ours. Check the link you were sent.")
    return private(render(request, "publicapi/receipt.html",
                          {"receipt": receipts.build(link.appointment), "pay_url": payments.pay_url(link)}))
