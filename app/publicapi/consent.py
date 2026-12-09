"""The text consent wording, by version, from data/consent-wording.yaml.
The website shows the current version and sends it back with the answer;
the server records it with the words of that version from the file, never
words from the browser (text-messages.md).

There is one consent from version 2026-11-18 (decision 0108): appointment
texts, which also cover the review request after the service. An answer
sent with version 2026-10-13, such as an offline request held while the
server was down, may still carry the old follow-up answer; it is accepted
and not recorded, since follow-up consent is no longer collected.

From version 2026-11-25 the wording has a heading, shown in bold on its own
line above the appointment words. The recorded wording is the heading, a
line break and the words, as the customer saw them.
"""

from functools import cache

import yaml
from django.conf import settings
from django.utils import timezone

from customers.models import Consent

from . import validate
from .http import bad_request


@cache
def wording():
    return yaml.safe_load((settings.DATA_DIR / "consent-wording.yaml").read_text())


def current():
    data = wording()
    version = data["current"]
    words = data["versions"][version]
    return {"version": version, "heading": words.get("heading", ""), "appointment": words["appointment"], "links": data["links"]}


def shown(version):
    """The words of a version as the form shows them: the heading, if any,
    on its own line above the appointment words."""
    words = wording()["versions"][version]
    return "\n".join(part for part in (words.get("heading"), words["appointment"]) if part)


def parse(value, field="consents"):
    """{"version": ..., "appointment": bool}, checked. A follow_up answer
    from the older wording is accepted and left out."""
    validate.only(value, ["version", "appointment"], ["follow_up"], field=field)
    version = value["version"]
    if not isinstance(version, str) or version not in wording()["versions"]:
        raise bad_request(f"{field}.version", "The consent wording has changed. Please reload the page.")
    if "follow_up" in value:
        validate.boolean(value["follow_up"], f"{field}.follow_up")
    return {"version": version, "appointment": validate.boolean(value["appointment"], f"{field}.appointment")}


def record(customer, phone, answers, when=None):
    """One appointment-text Consent row, yes or no, with the words shown."""
    when = when or timezone.now()
    return [
        Consent.objects.create(
            customer=customer, kind=Consent.Kind.APPOINTMENT, granted=answers["appointment"], phone=phone,
            source=Consent.Source.WEB_FORM, wording_version=answers["version"], wording=shown(answers["version"]), recorded_at=when,
            agreed_at=when,
        )
    ]
