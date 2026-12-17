"""A fake Quo contacts API for the tests: it stands in for
messaging.quo.transport, answers like Quo's API 2026-03-30 did to the probe
of 2026-12-17 and records each call: an address property in one line taken
and one in parts refused with 400; 409 for a second create with the same
source and externalId; search by externalId, number or email; 500 for the
contact list and for a value too long. Every name, number, email and
address in the tests is made up."""

import itertools
from unittest import mock

from messaging import quo

from . import quo_target

DUPLICATE = "Failed to create contact because a contact with the same source and external ID already exists"
# The longest values the fake takes; Quo's own limits for the names are
# unknown, but a 300-character role got 500.
LIMITS = {"firstName": 100, "lastName": 100, "company": 100, "role": 100, "sourceUrl": 200}


class FakeContacts:
    def __init__(self):
        self.contacts = {}
        self.calls = []
        self.failures = []
        self.ids = itertools.count(1)

    # Set-up --------------------------------------------------------------

    def existing(self, first, last="", company="", source="openphone", numbers=(), emails=(), external_id=None, extra=()):
        """A contact the owner or an integration made in Quo. extra holds
        more properties, as (type, name, value)."""
        contact = self.new_contact({"firstName": first, "lastName": last or None, "company": company or None,
                                    "source": source, "externalId": external_id})
        for number in numbers:
            self.new_property(contact, "phone-number", "Phone", quo.e164(number))
        for email in emails:
            self.new_property(contact, "email", "Email", email)
        for kind, name, value in extra:
            self.new_property(contact, kind, name, value)
        return contact["id"]

    def fail(self, method, prefix, status, after=False):
        """The next call of method to a path starting with prefix answers
        status, or with "lost" gets no answer; with after, Quo did it first."""
        self.failures.append((method, prefix, status, after))

    # Reading -------------------------------------------------------------

    def of(self, key):
        return next((contact for contact in self.contacts.values() if contact.get("externalId") == key), None)

    def props(self, contact, name=None):
        return [prop for prop in contact["properties"].values() if name is None or prop["name"] == name]

    def value(self, contact, name):
        return [prop["value"] for prop in self.props(contact, name)]

    def made(self, method, prefix=""):
        return [call for call in self.calls if call[0] == method and call[1].startswith(prefix)]

    # The fake ------------------------------------------------------------

    def patch(self):
        patches = [mock.patch("messaging.quo.transport", side_effect=self.transport), mock.patch.object(quo_target, "PACE", 0)]

        class Both:
            def __enter__(inner):
                for item in patches:
                    item.start()
                return self

            def __exit__(inner, *exc):
                for item in patches:
                    item.stop()

            def start(inner):
                return inner.__enter__()

            def stop(inner):
                inner.__exit__()

        return Both()

    def new_contact(self, fields):
        contact_id = f"CTfake{next(self.ids):04d}"
        contact = {"id": contact_id, **fields, "properties": {}}
        self.contacts[contact_id] = contact
        return contact

    def new_property(self, contact, kind, name, value):
        property_id = f"PRfake{next(self.ids):04d}"
        contact["properties"][property_id] = {"id": property_id, "type": kind, "name": name, "value": value}
        return contact["properties"][property_id]

    @staticmethod
    def shown(contact, properties=False):
        found = {key: value for key, value in contact.items() if key != "properties"}
        if properties:
            found["properties"] = list(contact["properties"].values())
        return found

    def transport(self, method, path, *, params=None, body=None):
        self.calls.append((method, path, params, body))
        for index, (fail_method, prefix, status, after) in enumerate(self.failures):
            if fail_method == method and path.startswith(prefix):
                del self.failures[index]
                if after:
                    self.answer(method, path, params or {}, body)
                if status == "lost":
                    raise quo.QuoError(None, "TimeoutError")
                return status, {"title": "Made-up failure"}
        return self.answer(method, path, params or {}, body)

    def answer(self, method, path, params, body):
        parts = path.strip("/").split("/")
        if parts[0] == "contacts" and len(parts) <= 2 and method in ("POST", "PATCH") and too_long(body):
            return 500, {"title": "Internal Server Error"}
        if parts == ["contacts"] and method == "POST":
            if body.get("source") and body.get("externalId") and any(
                    contact.get("source") == body["source"] and contact.get("externalId") == body["externalId"]
                    for contact in self.contacts.values()):
                return 409, {"message": DUPLICATE, "title": "Conflict"}
            return 201, {"data": self.shown(self.new_contact(dict(body)))}
        if parts == ["contacts"] and method == "GET":
            # Quo's contact list answered 500 to the probe.
            return 500, {"title": "Internal Server Error"}
        if parts == ["contacts", "search"]:
            return 200, {"data": self.search(params)[:50]}
        contact = self.contacts.get(parts[1]) if len(parts) > 1 else None
        if contact is None:
            return 404, {"title": "Not Found"}
        if len(parts) == 2:
            if method == "GET":
                return 200, {"data": self.shown(contact)}
            if method == "PATCH":
                contact.update(body)
                return 200, {"data": self.shown(contact)}
            if method == "DELETE":
                del self.contacts[contact["id"]]
                return 204, {}
        if parts[2] == "properties" and len(parts) == 3:
            if method == "GET":
                return 200, {"data": list(contact["properties"].values()), "nextCursor": None}
            if not isinstance(body["value"], str):
                return 400, {"title": "Bad Request"}
            return 200, {"data": self.new_property(contact, body["type"], body.get("name"), body["value"])}
        if parts[2] == "properties":
            prop = contact["properties"].get(parts[3])
            if prop is None:
                return 404, {"title": "Not Found"}
            if method == "PATCH":
                prop.update({key: value for key, value in body.items() if value is not None})
                return 200, {"data": prop}
            if method == "DELETE":
                del contact["properties"][parts[3]]
                return 204, {}
        if parts[2] == "shares":
            return 200, {"data": [{"type": "organization"}]}
        return 404, {"title": "Not Found"}

    def search(self, params):
        external_ids = params.get("externalId") or params.get("externalId[in]")
        if external_ids:
            wanted = set(external_ids.split(","))
            return [self.shown(contact, properties=params.get("include") == "properties")
                    for contact in self.contacts.values() if contact.get("externalId") in wanted]
        numbers = params.get("phoneNumber") or params.get("phoneNumber[in]")
        emails = params.get("email") or params.get("email[in]")
        wanted_numbers = set(numbers.split(",")) if numbers else set()
        wanted_emails = {email.lower() for email in emails.split(",")} if emails else set()
        found = []
        for contact in self.contacts.values():
            values = {prop["value"] for prop in contact["properties"].values() if prop["type"] == "phone-number"}
            mails = {str(prop["value"]).lower() for prop in contact["properties"].values() if prop["type"] == "email"}
            if values & wanted_numbers or mails & wanted_emails:
                found.append(self.shown(contact, properties=params.get("include") == "properties"))
        return found


def too_long(body):
    return any(len(str(body.get(name) or "")) > limit for name, limit in LIMITS.items())
