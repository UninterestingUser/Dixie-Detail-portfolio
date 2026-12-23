"""What a website request's screen shows (decision 0182): the same facts,
in the same order, whichever kind it is: who, the vehicle, the service, the
place and the notes. The views and their buttons are in request_views."""

from billing.methods import PaymentMethod
from core import formats
from core.scheduling import format_minutes
from pricebook.models import PricebookVersion
from pricebook.pricing import reference_prices

from .forms import condition_chips
from .templatetags.control import percent


def joined(*parts):
    return " · ".join(str(part) for part in parts if part)


def fact(icon, title, subs=(), **more):
    return {"icon": icon, "title": title, "subs": [sub for sub in subs if sub], **more}


def place_fact(address, drive, tax, typed=""):
    """The address, then its jurisdiction, tax rate and drive in one line."""
    if address is None:
        return fact("place", typed or "No address", badge="Not checked" if typed else "")
    line = joined(
        (tax.jurisdiction.name if tax.jurisdiction else "No jurisdiction") if tax else "", f"{percent(tax.rate)}%" if tax else "",
        f"{format_minutes(drive.minutes)} drive" if drive else "Drive unknown",
    )
    badge = "Check tax" if tax and tax.needs_check else "Estimated" if drive and drive.estimated else ""
    return fact("place", str(address), [line], badge=badge)


def pays_by(method):
    return f"Pays by {dict(PaymentMethod.choices).get(method, method)}" if method else ""


def quote_facts(item, add_ons, level_is_custom, drive, tax):
    level = ""
    if item.condition_level:
        level = f"Condition {item.condition_level}" + (": Custom" if level_is_custom else "")
    kind = joined(item.vehicle_class, item.size_variant.label if item.size_variant else "")
    return [
        fact("directions_car", item.vehicle_text or "Not given", [kind]),
        fact("brush", item.service or "Not sure", [level, ", ".join(add_on.name for add_on in add_ons),
                                                    f"Preferred days: {item.preferred_days}" if item.preferred_days else ""]),
        place_fact(item.service_address, drive, tax, item.address_text),
        fact("note", item.description, ["Sent while offline, so no photos. They were told to text them." if item.request_id else ""]),
    ]


def time_facts(item, drive, tax):
    inputs = item.inputs or {}
    wants = f"Wants {formats.short_when(item.preferred_start)}" if item.preferred_start else "No time given"
    facts = [
        fact("directions_car", inputs.get("vehicle_text") or "Not priced", [inputs.get("color")]),
        fact("brush", inputs.get("service") or "Not given", [", ".join(inputs.get("add_ons") or []), wants, pays_by(inputs.get("payment_method"))]),
        place_fact(item.service_address, drive, tax),
    ]
    if item.preferred_note:
        facts.append(fact("note", item.preferred_note))
    return facts


def second_vehicle_facts(item, drive, tax):
    quote = item.web_quote.quote
    vehicle = item.vehicle
    same_day = item.reason == item.Reason.SAME_DAY
    other = item.same_day_appointment
    return [
        fact("directions_car", str(vehicle), [joined(quote.vehicle_class, quote.size_variant.label if quote.size_variant else "")]),
        fact("brush", quote.service.name, [
            ", ".join(add_on.name for add_on in quote.add_ons.order_by("name")), f"Wants {formats.short_when(item.start)}", pays_by(item.payment_method)]),
        place_fact(item.service_address, drive, tax),
        fact("note", item.get_reason_display(), [
            "" if not same_day else "It's no longer on file." if other is None else "", "The time isn't held."],
            job=other if same_day else None),
    ]


def level_prices(item, add_ons):
    """The same job at each condition the pricebook has a price for, lowest
    first, beside a hand price (decision 0103): {level, price, minutes}."""
    if item.condition_level is None or item.service is None or item.vehicle_class is None:
        return []
    names = dict(condition_chips(PricebookVersion.current())[0])
    return [{"level": names.get(job.condition_level, job.condition_level), "price": job.total_before_tax, "minutes": job.time_on_site.total_minutes}
            for job in reference_prices(item.service, item.vehicle_class, item.size_variant, add_ons)]
