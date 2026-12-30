"""Where a job is, before its address is saved: the point for the drive and
an unsaved address for the tax (decisions 0180 and 0198). Price & book and the
booking's live price use it. A lookup is made once and kept in the session, so
the days loaded later, and the next choice, need no second one."""

from dataclasses import dataclass
from decimal import Decimal

from customers.models import Address
from geo import census, http as geo_http, service_area
from geo.verification import VerificationError, parse_location

from .location_views import kept_place

FOUND = "found_places"
KEEP_FOUND = 5


@dataclass
class Place:
    """Where the job is: its point, for the drive between jobs, and an
    address, for the tax (the customer's own, or one not saved)."""

    point: tuple
    address: Address


def find_place(street, zip_code, purpose, city="", state=""):
    """(latitude, longitude, county, city) for a typed street and ZIP code,
    with the Census geocoder, or pasted coordinates (county and city ""); None
    without a street. Raises VerificationError."""
    if not street:
        return None
    try:
        return (*parse_location(street), "", "")
    except VerificationError:
        pass
    if not zip_code:
        raise VerificationError("Add the ZIP code to find the address.")
    try:
        match = census.geocode(street, city, state or service_area.home_state(), zip_code)
    except geo_http.FetchError as error:
        raise VerificationError(f"The Census geocoder can't be reached, so {purpose}.") from error
    if match is None:
        raise VerificationError("Address not found. Check the street and ZIP, or leave it out.")
    # "100 EXAMPLE ST NW, CLEVELAND, TN, 37311": the city, spelled as a name.
    parts = [part.strip() for part in match.get("matched_address", "").split(",")]
    found = service_area.nice_county(parts[1]) if len(parts) == 4 else ""
    return float(match["latitude"]), float(match["longitude"]), match.get("county", ""), found


def found_key(street, zip_code, city="", state=""):
    return "|".join(part for part in (street, zip_code, city, state)).casefold()


def looked_up(session, street, zip_code, again=False, city="", state=""):
    """{"point", "county", "city"} of a typed street and ZIP code, looked up
    once: the answer is kept in the session. again is a later batch of days,
    which takes a failed lookup's answer too. Raises VerificationError."""
    key = found_key(street, zip_code, city, state)
    kept = session.get(FOUND, {})
    found = kept.get(key)
    if found is None or ("error" in found and not again):
        try:
            latitude, longitude, county, name = find_place(street, zip_code, "the tax and the drive aren't counted", city, state)
            found = {"point": [latitude, longitude], "county": county, "city": name}
        except VerificationError as error:
            found = {"error": str(error)}
        kept.pop(key, None)
        session[FOUND] = dict(list({**kept, key: found}.items())[-KEEP_FOUND:])
    if "error" in found:
        raise VerificationError(found["error"])
    return found


def city_found(session, street, zip_code):
    """The city an earlier lookup gave a street and ZIP code, or ""."""
    return session.get(FOUND, {}).get(found_key(street, zip_code), {}).get("city", "")


def place_for(session, street, zip_code, place_id="", again=False, city="", state=""):
    """The place of an address not on record: a picked suggestion, or typed.
    None without a street. Raises VerificationError."""
    if not street:
        return None
    kept = kept_place(session, place_id, line1=street, zip_code=zip_code)
    if kept is not None:
        address = Address(line1=kept["line1"], city=kept["city"], state=kept["state"], zip_code=kept["zip_code"], county=kept["county"],
                          latitude=Decimal(kept["latitude"]), longitude=Decimal(kept["longitude"]))
        return Place((float(address.latitude), float(address.longitude)), address)
    found = looked_up(session, street, zip_code, again, city, state)
    latitude, longitude = found["point"]
    return Place((latitude, longitude), Address(
        line1=street, city=city or found.get("city", ""), state=state or service_area.home_state(), county=found["county"], zip_code=zip_code,
        latitude=Decimal(str(latitude)), longitude=Decimal(str(longitude))))
