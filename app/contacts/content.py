"""What each contact holds, built once from the customer, apart from any
address book it is sent to (decision 0174). Quo is the only target today
(contacts.quo_target); Google Contacts may become a second one, from the
same Contact.

- A customer: first and last name, company, the mobile number labeled
  Mobile, the email, each current address on one line, the current
  vehicles joined with semicolons, and each second contact on the
  customer's own number, as "Jane Smith (wife)", labeled Also on this
  number.
- A second contact: the name split into first and last at the last space,
  a role ("Spouse of Pat Example", or "Second contact for Pat Example"),
  the customer's company, their own number, and the customer's current
  addresses and vehicles. No email.
- Both: the key, which is the externalId ("customer:12" or
  "second-contact:5"), and the customer's page in the control app.

A customer or second contact with no number has no contact: nothing is sent
to Quo until a number is entered. A second contact on the customer's own
number has none either: it is named on the customer's contact instead, so a
call from that number shows one contact and no match goes to Alerts.

Nothing is longer than Quo takes (the probe of 2026-12-17): the names,
company and role are cut at a word to 100 characters, ending with "…",
and a page link over 200 characters is left out, with the reason kept in
left_out. Quo answers 500, not 400, to a value too long.

Test records have no contact. Nothing here logs anything.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field

from django.conf import settings
from django.urls import reverse

from customers.models import Customer

# Quo refuses a longer sourceUrl.
SOURCE_URL_MAX = 200
# The most this system sends for a first or last name, company or role.
TEXT_MAX = 100
ELLIPSIS = "…"


@dataclass
class Contact:
    key: str
    kind: str
    record_id: int
    customer_id: int
    first_name: str
    last_name: str = ""
    company: str = ""
    role: str = ""
    # 10 digits, or "".
    phone: str = ""
    email: str = ""
    addresses: list = field(default_factory=list)
    vehicles: list = field(default_factory=list)
    source_url: str = ""
    # Why something was left out, such as the page link: shown on Admin,
    # Contacts in Quo. No personal details.
    left_out: list = field(default_factory=list)
    # Second contacts on the customer's own number: "Jane Smith (wife)".
    also: list = field(default_factory=list)

    @property
    def vehicles_text(self):
        return "; ".join(self.vehicles)

    def fingerprint(self):
        """A hash of everything the contact holds, to tell whether it changed
        since it was last sent."""
        return digest(json.dumps(asdict(self), sort_keys=True))


def digest(text):
    return hashlib.sha256(str(text).encode()).hexdigest()


def customer_key(pk):
    return f"customer:{pk}"


def second_contact_key(pk):
    return f"second-contact:{pk}"


def control_app_base():
    """https:// and the control app's tailnet name, the first name in
    DJANGO_ALLOWED_HOSTS ending in .ts.net, or "" when there is none."""
    for host in settings.ALLOWED_HOSTS:
        if host.endswith(".ts.net"):
            return f"https://{host}"
    return ""


def full_page_url(customer_id):
    base = control_app_base()
    return base + reverse("customer", args=[customer_id]) if base else ""


def page_url(customer_id):
    """The customer's page, or "" when there is no tailnet name or the link
    is longer than Quo takes."""
    url = full_page_url(customer_id)
    return url if len(url) <= SOURCE_URL_MAX else ""


def page_url_left_out(customer_id):
    """Why the page link is left out, or ""."""
    url = full_page_url(customer_id)
    if len(url) <= SOURCE_URL_MAX:
        return ""
    return f"The link to the control app page is {len(url)} characters; Quo takes at most {SOURCE_URL_MAX}, so it is left out."


def fit(text, limit=TEXT_MAX):
    """text, or when longer than limit, cut at the last word that fits and
    ended with "…", at most limit characters in all."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    # One character more than fits beside the "…", so a word that ends just
    # where the room does is kept whole.
    cut = text[:limit - len(ELLIPSIS) + 1]
    cut = cut[:cut.rfind(" ")] if " " in cut else cut[:-1]
    return cut.rstrip(" ,;:-–—") + ELLIPSIS


def one_line(address):
    """ "123 Main St, Apt 4, Calhoun, TN 37309" """
    street = ", ".join(part.strip() for part in (address.line1, address.line2) if part and part.strip())
    place = f"{address.state} {address.zip_code}".strip()
    return ", ".join(part for part in (street, address.city.strip(), place) if part)


def split_name(name):
    """First and last name, split at the last space."""
    name = " ".join((name or "").split())
    if " " not in name:
        return name, ""
    first, last = name.rsplit(" ", 1)
    return first, last


def shared_parts(customer):
    """The customer's current addresses and vehicles, oldest first, as the
    control app names them."""
    addresses = [one_line(address) for address in customer.addresses.filter(active=True).order_by("pk")]
    vehicles = [str(vehicle) for vehicle in customer.vehicles.filter(active=True).order_by("pk")]
    return addresses, vehicles


def left_out(customer_id):
    reason = page_url_left_out(customer_id)
    return [reason] if reason else []


def also_name(contact):
    """ "Jane Smith (wife)", or "Jane Smith (second contact)" with no
    relationship recorded."""
    name = " ".join((contact.name or "").split())
    relationship = " ".join((contact.relationship or "").split()).lower() or "second contact"
    return fit(f"{name} ({relationship})")


def on_customer_number(customer, contact):
    """The second contact has the customer's own number."""
    return bool(customer.mobile) and contact.phone == customer.mobile


def for_customer(customer, addresses=None, vehicles=None, also=None):
    if addresses is None:
        addresses, vehicles = shared_parts(customer)
    if also is None:
        also = [also_name(contact) for contact in customer.second_contacts.order_by("pk") if on_customer_number(customer, contact)]
    return Contact(
        key=customer_key(customer.pk), kind="customer", record_id=customer.pk, customer_id=customer.pk,
        first_name=fit(customer.first_name), last_name=fit(customer.last_name), company=fit(customer.company),
        phone=customer.mobile or "", email=customer.email.strip(), addresses=addresses, vehicles=vehicles,
        source_url=page_url(customer.pk), left_out=left_out(customer.pk), also=also,
    )


def for_second_contact(contact, customer=None, addresses=None, vehicles=None):
    customer = customer or contact.customer
    if addresses is None:
        addresses, vehicles = shared_parts(customer)
    first, last = split_name(contact.name)
    relationship = contact.relationship.strip()
    role = f"{relationship} of {customer}" if relationship else f"Second contact for {customer}"
    return Contact(
        key=second_contact_key(contact.pk), kind="second-contact", record_id=contact.pk, customer_id=customer.pk,
        first_name=fit(first), last_name=fit(last), company=fit(customer.company), role=fit(role), phone=contact.phone or "",
        addresses=addresses, vehicles=vehicles, source_url=page_url(customer.pk), left_out=left_out(customer.pk),
    )


@dataclass
class Sorted:
    """A customer's records, sorted by what goes to Quo."""

    contacts: list = field(default_factory=list)
    # Keys of records with no number: not sent.
    no_number: list = field(default_factory=list)
    # Keys of second contacts on the customer's own number: named on the
    # customer's contact, with none of their own.
    on_customer_number: list = field(default_factory=list)


def sort(customer):
    """Sorted for the customer; empty for a test record."""
    found = Sorted()
    if customer.is_test:
        return found
    addresses, vehicles = shared_parts(customer)
    seconds = list(customer.second_contacts.order_by("pk"))
    also = [second for second in seconds if on_customer_number(customer, second)]
    if customer.mobile:
        found.contacts.append(for_customer(customer, addresses, vehicles, [also_name(second) for second in also]))
    else:
        found.no_number.append(customer_key(customer.pk))
    for second in seconds:
        if second in also:
            found.on_customer_number.append(second_contact_key(second.pk))
        elif not second.phone:
            found.no_number.append(second_contact_key(second.pk))
        else:
            found.contacts.append(for_second_contact(second, customer, addresses, vehicles))
    return found


def contacts_of(customer):
    """[Contact] for the customer and each second contact that goes to Quo:
    each with a number, except a second contact on the customer's own
    number. [] for a test record."""
    return sort(customer).contacts


def contacts_of_id(customer_id):
    customer = Customer.objects.filter(pk=customer_id).first()
    return customer, (contacts_of(customer) if customer else [])
