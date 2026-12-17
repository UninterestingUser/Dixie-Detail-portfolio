"""Quo's contacts API (version 2026-03-30, read 2026-12-17, and the probe
of 2026-12-17), through messaging.quo.call with the same key, QUO_API_KEY.
Only this module knows Quo's shapes; contacts.content builds what a contact
holds.

- POST /contacts creates a contact from firstName (required), lastName,
  company, role, source, sourceUrl and externalId; 201. A second contact
  with the same source and externalId is refused with 409, so a create is
  safe to repeat.
- PATCH /contacts/{id} changes those fields; DELETE /contacts/{id}, 204.
- Phone numbers, emails and everything else are properties:
  POST /contacts/{id}/properties {type, name, value} answers with the
  property's ID; PATCH and DELETE /contacts/{id}/properties/{propertyId};
  GET /contacts/{id}/properties lists them, 50 a page, with nextCursor.
- An address is a property of type "address" with the one-line value.
  Quo refuses one in parts (an object) with 400.
- GET /contacts/search finds contacts by externalId, phoneNumber or email
  (or [in], up to 50 values), with include=properties: at most 50
  contacts, no further pages.
- GET /contacts (the list) answers 500, so nothing here uses it.
- A value too long (a sourceUrl over 200 characters, a 300-character role)
  is answered with 500, not 400. fields() never sends one: sourceUrl at
  most 200 characters, the names, company and role at most 100.
- 10 requests a second per key, shared with the texts: every call here
  waits PACE after the one before, leaving room for texts.

Nothing here logs or returns in an error a name, number, email or address.
"""

import re
import time
from dataclasses import dataclass, field

from messaging import quo

from . import content

SOURCE = "dixie-detail"
# At most 4 calls a second, so the texts keep 6 of Quo's 10.
PACE = 0.25
# Sources of contacts Quo keeps read-only: synced from Google, the phone's
# own contacts, or another integration (openphone-hubspot and the like).
READ_ONLY_SOURCES = ("google-people", "google", "device", "microsoft", "outlook")
READ_ONLY_PREFIXES = ("openphone-",)
SEARCH_LIMIT = 50

PHONE, EMAIL, ADDRESS, VEHICLES, ALSO = "phone", "email", "address", "vehicles", "also"
WRITES = ("POST", "PATCH", "DELETE")
SLOTS = (PHONE, EMAIL, ADDRESS, VEHICLES, ALSO)
LABELS = {PHONE: "Mobile", EMAIL: "Email", ADDRESS: "Address", VEHICLES: "Vehicles", ALSO: "Also on this number"}

_last_call = [0.0]


def paced(method, path, **options):
    """quo.call, paced. A QuoError from it says whether the call was a
    write (error.write), which sync gives up on after a few 5xx answers."""
    wait = _last_call[0] + PACE - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    try:
        return quo.call(method, path, **options)
    except quo.QuoError as error:
        error.write = method in WRITES
        raise
    finally:
        _last_call[0] = time.monotonic()


# Errors, without personal details -------------------------------------------

PERSONAL = [
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    (re.compile(r"\+?\d[\d\s().-]{6,}\d"), "[number]"),
]


def reason(error):
    """Quo's status and short title, with anything like a number or an email
    taken out, for last_error and the logs."""
    if isinstance(error, quo.QuoError):
        text = (f"Quo answered {error.status}" if error.status else "No answer from Quo") + (f": {error.title}" if error.title else "")
    else:
        text = type(error).__name__
    for pattern, replacement in PERSONAL:
        text = pattern.sub(replacement, text)
    return text[:200]


# What a contact holds, as Quo takes it -----------------------------------------


def fields(contact):
    """The contact's own fields. A customer's role is not the system's, so
    it is left out; empty values are sent as null, which clears them.
    Nothing is longer than Quo takes."""
    url = contact.source_url if len(contact.source_url or "") <= content.SOURCE_URL_MAX else ""
    body = {
        "firstName": content.fit(contact.first_name) or "(no name)",
        "lastName": content.fit(contact.last_name) or None,
        "company": content.fit(contact.company) or None,
        "source": SOURCE,
        "externalId": contact.key,
        "sourceUrl": url or None,
    }
    if contact.kind == "second-contact":
        body["role"] = content.fit(contact.role) or None
    return body


def values(contact):
    """{slot: [(type, name, value)]} for the properties the system manages."""
    return {
        PHONE: [("phone-number", LABELS[PHONE], quo.e164(contact.phone))] if contact.phone else [],
        EMAIL: [("email", LABELS[EMAIL], contact.email)] if contact.email else [],
        ADDRESS: [("address", LABELS[ADDRESS], line) for line in contact.addresses],
        VEHICLES: [("string", LABELS[VEHICLES], contact.vehicles_text)] if contact.vehicles else [],
        ALSO: [("string", LABELS[ALSO], name) for name in contact.also],
    }


# Calls -------------------------------------------------------------------


def create(contact):
    """The new contact's Quo ID. Raises QuoError; 409 when one with this
    externalId exists already."""
    answer = paced("POST", "/contacts", body=fields(contact))
    quo_id = (answer.get("data") or {}).get("id")
    if not quo_id:
        raise quo.QuoError(None, "Quo's answer had no contact ID")
    return quo_id


def update(quo_id, body):
    paced("PATCH", f"/contacts/{quo_id}", body=body)


def delete(quo_id):
    """Delete the contact; one already gone is fine."""
    try:
        paced("DELETE", f"/contacts/{quo_id}")
    except quo.QuoError as error:
        if error.status != 404:
            raise


def get(quo_id):
    return paced("GET", f"/contacts/{quo_id}").get("data") or {}


def find_own(key):
    """The Quo ID of the contact with this externalId and our source, or "".
    By search: the list, GET /contacts, answers 500."""
    answer = paced("GET", "/contacts/search", params={"externalId": key})
    for found in answer.get("data") or []:
        if found.get("externalId") == key and found.get("source") == SOURCE and found.get("id"):
            return found["id"]
    return ""


def list_properties(quo_id):
    found, after = [], None
    for _ in range(20):
        params = {"limit": 50, **({"after": after} if after else {})}
        answer = paced("GET", f"/contacts/{quo_id}/properties", params=params)
        found += answer.get("data") or []
        after = answer.get("nextCursor")
        if not after:
            break
    return found


def add_property(quo_id, kind, name, value):
    answer = paced("POST", f"/contacts/{quo_id}/properties", body={"type": kind, "name": name, "value": value})
    property_id = (answer.get("data") or {}).get("id")
    if not property_id:
        raise quo.QuoError(None, "Quo's answer had no property ID")
    return property_id


def update_property(quo_id, property_id, value):
    paced("PATCH", f"/contacts/{quo_id}/properties/{property_id}", body={"value": value})


def delete_property(quo_id, property_id):
    try:
        paced("DELETE", f"/contacts/{quo_id}/properties/{property_id}")
    except quo.QuoError as error:
        if error.status != 404:
            raise


# Search --------------------------------------------------------------------


@dataclass
class Found:
    """A Quo contact as search returned it."""

    quo_id: str
    source: str = ""
    external_id: str = ""
    name: str = ""
    company: str = ""
    numbers: list = field(default_factory=list)
    emails: list = field(default_factory=list)

    @property
    def ours(self):
        return self.source == SOURCE

    @property
    def read_only(self):
        source = (self.source or "").lower()
        return source in READ_ONLY_SOURCES or source.startswith(READ_ONLY_PREFIXES)

    def shown(self):
        """What a match shows beside the record."""
        return {"name": self.name, "company": self.company, "numbers": self.numbers, "emails": self.emails, "source": self.source}


def digits(value):
    only = "".join(ch for ch in str(value or "") if ch.isdigit())
    return only[1:] if len(only) == 11 and only.startswith("1") else only


def property_value(item):
    value = item.get("value")
    if isinstance(value, dict):
        value = value.get("value") or value.get("number") or value.get("email") or ""
    return value if isinstance(value, str) else ""


def parse(item):
    """A Found from a search result, tolerant of where Quo puts the numbers
    and emails: properties (2026-03-30), or v1's phoneNumbers and emails."""
    numbers, emails = [], []
    for prop in item.get("properties") or []:
        kind, value = (prop.get("type") or "").lower(), property_value(prop)
        if kind in ("phone-number", "phone_number", "phonenumber", "phone") and value:
            numbers.append(digits(value))
        elif kind == "email" and value:
            emails.append(value.strip().lower())
    for prop in item.get("phoneNumbers") or []:
        numbers.append(digits(property_value(prop)))
    for prop in item.get("emails") or []:
        emails.append(property_value(prop).strip().lower())
    name = " ".join(part for part in (item.get("firstName"), item.get("lastName")) if part)
    return Found(
        quo_id=item.get("id") or "", source=item.get("source") or "", external_id=item.get("externalId") or "",
        name=name, company=item.get("company") or "", numbers=sorted(set(filter(None, numbers))),
        emails=sorted(set(filter(None, emails))),
    )


def search(phones=(), emails=()):
    """[Found] for every Quo contact with one of these 10-digit numbers or
    emails. A batch that fills Quo's 50 is split, so none is missed."""
    found = {}
    for name, given in (("phoneNumber", [quo.e164(phone) for phone in phones]), ("email", list(emails))):
        pending = [given[start:start + SEARCH_LIMIT] for start in range(0, len(given), SEARCH_LIMIT)]
        while pending:
            batch = pending.pop()
            if not batch:
                continue
            params = {"include": "properties", name if len(batch) == 1 else f"{name}[in]": batch[0] if len(batch) == 1 else ",".join(batch)}
            items = paced("GET", "/contacts/search", params=params).get("data") or []
            if len(items) >= SEARCH_LIMIT and len(batch) > 1:
                half = len(batch) // 2
                pending += [batch[:half], batch[half:]]
                continue
            for item in items:
                result = parse(item)
                if result.quo_id:
                    found[result.quo_id] = result
    return list(found.values())
