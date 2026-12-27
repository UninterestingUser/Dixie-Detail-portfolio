"""The public API's endpoints, all under /api/public/v1/ (public-api.md).
Each view checks its input strictly and answers JSON; http.api_view adds
CORS, the rate limit and the generic errors."""

import json
import logging

from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import bookings, catalog, lookups, quote_requests, quotes, time_requests, validate
from .http import ApiError, api_view, bad_request, check_rate, read_json

log = logging.getLogger("publicapi")

# Pricebook and catalog answers change rarely; the website and browsers may
# keep them five minutes.
CACHE_SECONDS = 300


def until_midnight():
    """How long an answer with sale prices may be kept: never past midnight,
    when a sale can start or end (decision 0189)."""
    left = (catalog.next_midnight() - timezone.now()).total_seconds()
    return max(0, min(CACHE_SECONDS, int(left)))


@api_view(["GET"], "read", cache_seconds=until_midnight)
def services(request):
    return catalog.pricebook()


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def reviews(request):
    """The reviews shown on the website, in the owner's order (decision 0109)."""
    query(request, ())
    return catalog.reviews()


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def price_table(request):
    query(request, ())
    return catalog.price_table()


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def booking_options(request):
    return catalog.booking_options()


def query(request, allowed):
    for name in request.GET:
        if name not in allowed:
            raise bad_request(name)
    return request.GET


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def vehicle_years(request):
    query(request, ())
    return catalog.years()


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def vehicle_makes(request):
    params = query(request, ("year",))
    return catalog.makes(validate.integer(params.get("year"), "year", 1900, 2100))


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def vehicle_models(request):
    params = query(request, ("year", "make"))
    year = validate.integer(params.get("year"), "year", 1900, 2100)
    return catalog.models(year, validate.text(params.get("make"), "make", 60))


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def vehicle_lookup(request):
    params = query(request, ("year", "make", "model", "type", "size"))
    vehicle = catalog.parse_vehicle({name: params[name] for name in ("year", "make", "model", "type") if name in params})
    size = validate.integer(params.get("size"), "size", 1, 9, required=False)
    return catalog.lookup_json(catalog.resolve(vehicle, size))


@api_view(["GET"], "read", cache_seconds=CACHE_SECONDS)
def photo_cards(request):
    query(request, ())
    return {"photo_cards": catalog.cards_json()}


@api_view(["POST"], "lookup_session")
def lookup_session(request):
    return lookups.open_session(request, read_json(request))


@api_view(["POST"], "address")
def addresses(request):
    """One public address lookup, counted on its lookup session and
    against the day's public share of Google calls (decision 0115)."""
    data = read_json(request)
    validate.only(data, ["place_id", "lookup_session"], ["session_token"])
    if not isinstance(data["place_id"], str) or len(data["place_id"]) > 300:
        raise bad_request("place_id")
    session_token = data.get("session_token") or ""
    if not isinstance(session_token, str) or len(session_token) > 64:
        raise bad_request("session_token")
    lookups.use(data["lookup_session"])
    return 201, quotes.place_json(quotes.verify_place(data["place_id"], session_token))


@api_view(["POST"], "quote")
def create_quote(request):
    data = read_json(request)
    validate.only(data, ["vehicle", "service"], ["size", "condition", "add_ons", "place"])
    vehicle = catalog.parse_vehicle(data["vehicle"])
    size = validate.integer(data.get("size"), "size", 1, 9, required=False)
    service = quotes.parse_service(data["service"])
    condition = validate.integer(data.get("condition"), "condition", 1, 3, required=False)
    add_ons = quotes.parse_add_ons(data.get("add_ons"))
    place = quotes.find_place(validate.token(data["place"], "place")) if data.get("place") else None
    web = quotes.issue(catalog.resolve(vehicle, size), service, condition, add_ons, place, answered=size)
    return 201, quotes.quote_json(web)


@api_view(["GET"], "read")
def open_times(request):
    params = query(request, ("quote", "from", "days"))
    web = quotes.find_quote(validate.number(params.get("quote"), "quote"))
    first = validate.date(params["from"], "from") if "from" in params else None
    days = validate.integer(params.get("days"), "days", 1, quotes.MAX_DAYS, required=False) or 14
    return quotes.open_times_json(web, first, days)


@api_view(["POST"], "booking")
def create_booking(request):
    return bookings.book(request, read_json(request))


@api_view(["POST"], "upload_session")
def upload_session(request):
    return quote_requests.open_session(request, read_json(request))


@api_view(["POST"], "photo")
def upload_photo(request, session):
    return quote_requests.upload(request, session)


@api_view(["DELETE"], "photo")
def delete_photo(request, session, photo):
    return quote_requests.remove(request, session, photo)


@api_view(["POST"], "quote_request")
def create_quote_request(request):
    return quote_requests.send(request, read_json(request))


@api_view(["POST"], "offline")
def create_offline_quote_request(request):
    # The signature first, so an unsigned body is refused as unsigned
    # whatever it holds (decision 0114).
    time_requests.check_signature(request)
    return quote_requests.receive_offline(request, read_json(request))


@api_view(["POST"], "offline")
def create_time_request(request):
    time_requests.check_signature(request)
    return time_requests.receive(request, read_json(request))


@login_not_required
@csrf_exempt
def quo_webhook(request):
    """Quo's webhooks (messaging.webhooks, decision 0133): POST only, signed
    with QUO_WEBHOOK_SECRET, rate-limited like the rest of the API. No
    Turnstile and no CORS: only Quo's servers call it, never a browser.
    Anything unsigned is refused with 401 and never read further. Whether
    each signature verified, and when, goes to messaging.status for the
    control app's Texts screen (decision 0135); never the body."""
    from messaging import status, webhooks

    try:
        if request.method != "POST":
            raise ApiError(405, "method_not_allowed", "That isn't allowed here.")
        check_rate(request, "webhook")
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length > webhooks.MAX_BODY_BYTES:
            raise ApiError(413, "too_large", "That is too large.")
        body = request.body
        try:
            webhook_id = webhooks.verify(request.headers, body)
        except webhooks.SignatureError as error:
            log.warning("Quo webhook refused: %s", error)
            status.webhook_refused(error)
            raise ApiError(401, "unsigned", "This needs a valid signature.") from error
        status.webhook_verified()
        try:
            payload = webhooks.parse_payload(body)
        except (UnicodeDecodeError, ValueError) as error:
            raise ApiError(400, "bad_request", "That isn't a webhook event.") from error
        done = webhooks.handle(webhook_id, payload)
        log.info("Quo webhook %s: %s", str(payload.get("type", ""))[:60], done)
        response = JsonResponse({"ok": True})
    except ApiError as error:
        response = error.response()
    except ValueError:
        response = ApiError(400, "bad_request", "That isn't a webhook event.").response()
    except Exception:
        log.exception("Quo webhook failed")
        response = ApiError(500, "server_error", "Something went wrong on our side.").response()
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_not_required
@csrf_exempt
def stripe_webhook(request):
    """Stripe's webhook (billing.webhooks, decision 0144): POST only, signed
    with STRIPE_WEBHOOK_SECRET, rate-limited like the rest of the API, each
    event handled once. No Turnstile and no CORS: only Stripe's servers
    call it. Anything unsigned is refused with 401 and never read further.
    An event that fails part way is undone and answered 500, so Stripe
    sends it again."""
    from billing import stripe, webhooks

    try:
        if request.method != "POST":
            raise ApiError(405, "method_not_allowed", "That isn't allowed here.")
        check_rate(request, "webhook")
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length > stripe.MAX_BODY_BYTES:
            raise ApiError(413, "too_large", "That is too large.")
        body = request.body
        try:
            stripe.verify(request.headers.get("Stripe-Signature", ""), body)
        except stripe.SignatureError as error:
            log.warning("Stripe webhook refused: %s", error)
            raise ApiError(401, "unsigned", "This needs a valid signature.") from error
        try:
            event = json.loads(body.decode("utf-8"))
            if not isinstance(event, dict):
                raise ValueError("not an object")
        except (UnicodeDecodeError, ValueError) as error:
            raise ApiError(400, "bad_request", "That isn't a webhook event.") from error
        done = webhooks.handle(event)
        log.info("Stripe webhook %s: %s", str(event.get("type", ""))[:60], done)
        response = JsonResponse({"ok": True})
    except ApiError as error:
        response = error.response()
    except stripe.StripeError as error:
        log.warning("Stripe webhook: Stripe couldn't be read: %s", error)
        response = ApiError(503, "unavailable", "Try again later.").response()
    except ValueError:
        response = ApiError(400, "bad_request", "That isn't a webhook event.").response()
    except Exception:
        log.exception("Stripe webhook failed")
        response = ApiError(500, "server_error", "Something went wrong on our side.").response()
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
