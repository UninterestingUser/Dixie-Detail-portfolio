"""One formatter per placeholder (text-messages.md, decision 0143).

Each turns what the record holds into what the text shows. The send path
(templates.booking_details, day_of.on_my_way, the scheduler), the Text
wording preview and the two-part check all go through these, so a preview
reads exactly as the text will.

- {eta}: hour and minutes, no AM/PM, rounded up to 5 minutes: "8:05".
- {time}: with AM/PM: "8:00 AM".
- {date}: the weekday and the short month: "Thursday, Dec 3".
- {price}: always with cents: "$250.00".
- {phone}: "(423) 380-9120".
- {service}: the job's main services only, never add-ons, joined with
  " + ": "Full Detail", or "Full Detail + 1-Step Paint Correction".
- {customer_name}, {staff_name} and a typed {street}: recased only when the
  whole value is lowercase or all capitals, to title case with short words
  such as "St" and "NE" in their usual form; otherwise exactly as entered.
  A street from Google, and the catalog's make and model, are never recased.
- {make}, {model} and {vehicle}: as the catalog writes them.
- {method}: how a job was paid, in the customer's words, joined with
  "and": "card", "cash and Venmo" (decision 0144).
- {receipt}: the job's receipt page, on the business's own domain
  (decision 0190).
- {tip}: "including a $15.00 tip", or nothing when there was none.
"""

import datetime
import re
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

ETA_STEP = 5
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# What {make}, {model} and {vehicle} read when the job's vehicle doesn't
# say, and for a job with more than one vehicle.
ONE_VEHICLE, SEVERAL_VEHICLES = "vehicle", "vehicles"
# {service} for a job with no service line.
NO_SERVICE = "detail"
# {street} for a job with no address.
NO_STREET = "the address on your booking"


def plain_spaces(text):
    return " ".join((text or "").split())


# Times and dates ----------------------------------------------------------------


def round_up(moment, step=ETA_STEP):
    """The moment, in Eastern time, rounded up to the next step minutes."""
    local = timezone.localtime(moment)
    whole = local.replace(second=0, microsecond=0)
    if whole < local:
        whole += datetime.timedelta(minutes=1)
    return whole + datetime.timedelta(minutes=(-whole.minute) % step)


def clock(moment):
    """"8:05": the hour without a leading zero, and the minutes."""
    return f"{moment.hour % 12 or 12}:{moment.minute:02d}"


def eta(moment):
    """{eta}: "8:05", rounded up to 5 minutes, with no AM/PM."""
    return clock(round_up(moment))


def time(moment):
    """{time}: "8:00 AM", in Eastern time, whatever the server's locale."""
    local = timezone.localtime(moment)
    return f"{clock(local)} {'AM' if local.hour < 12 else 'PM'}"


def date(moment):
    """{date}: "Thursday, Dec 3", in Eastern time, with no period."""
    local = timezone.localtime(moment)
    return f"{WEEKDAYS[local.weekday()]}, {MONTHS[local.month - 1]} {local.day}"


# Money, the phone, the service ---------------------------------------------------


def price(amount):
    """{price}: "$1,234.56", always with cents, half a cent rounded up."""
    return f"${Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,}"


def phone(number):
    """{phone}: "(423) 380-9120", from a 10-digit number written any way."""
    digits = re.sub(r"\D", "", number or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError(f"A phone number has 10 digits: {number!r}")
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def service(names):
    """{service}: the main services, each once, joined with " + "."""
    names = [name for name in dict.fromkeys(plain_spaces(name) for name in names) if name]
    return " + ".join(names) or NO_SERVICE


# Typed values ------------------------------------------------------------------

# A street's short words in their usual form after recasing.
STREET_WORDS = {
    word.lower(): word
    for word in (
        "St", "Rd", "Ave", "Dr", "Ln", "Ct", "Blvd", "Hwy", "Pkwy", "Cir", "Pl", "Trl", "Ter", "Sq", "Pt", "Cv",
        "N", "S", "E", "W", "NE", "NW", "SE", "SW", "PO", "US", "SR",
    )
}
# Small words lowercase inside a street: "Lake of the Woods Dr".
STREET_SMALL = {"of", "the", "and"}
NAME_WORDS = {word.lower(): word for word in ("Jr", "Sr", "II", "III", "IV")}
ORDINAL = re.compile(r"^\d+(st|nd|rd|th)$", re.IGNORECASE)


def needs_recasing(text):
    """True when the whole value is lowercase or all capitals."""
    letters = [char for char in text if char.isalpha()]
    return bool(letters) and (text == text.lower() or text == text.upper())


def capitalize(part):
    """One part of a word in title case: "o'brien" is "O'Brien", "mcdonald"
    is "McDonald", "1st" stays "1st" and "12b" is "12B"."""
    if not part:
        return part
    if ORDINAL.match(part):
        return part.lower()
    if part[0].isdigit():
        return part.upper()
    if len(part) > 2 and part[1] == "'":
        return part[0].upper() + "'" + capitalize(part[2:])
    if len(part) > 2 and part.lower().startswith("mc"):
        return "Mc" + part[2].upper() + part[3:].lower()
    return part[0].upper() + part[1:].lower()


def title_case(text, words, small=frozenset()):
    out = []
    for index, word in enumerate(text.split()):
        key = word.lower().rstrip(".,")
        tail = word[len(key):]
        if key in words:
            out.append(words[key] + tail)
        elif index and key in small:
            out.append(word.lower())
        else:
            out.append("-".join(capitalize(part) for part in word.split("-")))
    return " ".join(out)


def recase_name(text):
    text = plain_spaces(text)
    return title_case(text, NAME_WORDS) if needs_recasing(text) else text


def recase_street(text):
    text = plain_spaces(text)
    return title_case(text, STREET_WORDS, STREET_SMALL) if needs_recasing(text) else text


def customer_name(first_name):
    """{customer_name}: the customer's first name as entered, recased only
    when all lowercase or all capitals. "" when the record has none, which
    render leaves out: "Hi {customer_name}," reads "Hi,"."""
    return recase_name(first_name)


def staff_name(name):
    """{staff_name}: the first word of the staff member's name, recased
    only when all lowercase or all capitals."""
    words = plain_spaces(name).split()
    return recase_name(words[0]) if words else ""


def street(line1, typed=True):
    """{street}: the street line only. A typed one is recased only when all
    lowercase or all capitals; one from Google is left as Google wrote it."""
    line1 = plain_spaces(line1)
    if not line1:
        return NO_STREET
    return recase_street(line1) if typed else line1


def address_street(address):
    """{street} for an address record: Google's when it came from a Google
    place, typed otherwise."""
    if address is None:
        return NO_STREET
    from customers.models import Address

    from_google = bool(address.google_place_id) or address.verification == Address.Verification.GOOGLE_PLACE
    return street(address.line1, typed=not from_google)


# Vehicles -----------------------------------------------------------------------


def vehicle_details(vehicles):
    """{make}, {model} and {vehicle} for a job's vehicles, never recased.
    {vehicle} is the year, make and model as on the booking, such as "2019
    Toyota RAV4", from what is known. A make or model not known reads
    "vehicle", and a job with more than one vehicle reads "vehicles", so a
    text never shows a blank or "None". Each vehicle is anything with year,
    make and model."""
    vehicles = [vehicle for vehicle in vehicles if vehicle is not None]
    if len(vehicles) > 1:
        return dict.fromkeys(("make", "model", "vehicle"), SEVERAL_VEHICLES)
    vehicle = vehicles[0] if vehicles else None
    make = plain_spaces(vehicle.make) if vehicle else ""
    model = plain_spaces(vehicle.model) if vehicle else ""
    year = str(vehicle.year) if vehicle and vehicle.year else ""
    return {
        "make": make or ONE_VEHICLE,
        "model": model or ONE_VEHICLE,
        "vehicle": " ".join(part for part in (year, make, model) if part) or ONE_VEHICLE,
    }


# Payments (decision 0144) -------------------------------------------------------

# How each method reads in a receipt.
METHOD_WORDS = {
    "card": "card", "cash_app_pay": "Cash App", "cash_app_direct": "Cash App", "venmo": "Venmo", "paypal": "PayPal",
    "cash": "cash", "bitcoin": "Bitcoin", "check": "check", "trade": "trade", "gift_card": "gift card",
}


def method(methods):
    """{method}: "card", "cash and card", "cash, Venmo and card", each once."""
    words = list(dict.fromkeys(METHOD_WORDS.get(str(name), str(name)) for name in methods))
    if len(words) <= 1:
        return words[0] if words else "payment"
    return ", ".join(words[:-1]) + " and " + words[-1]


def tip(amount):
    """{tip}: "including a $15.00 tip", or "" for none, which render leaves
    out with the comma before it."""
    return f"including a {price(amount)} tip" if amount and Decimal(amount) > 0 else ""
