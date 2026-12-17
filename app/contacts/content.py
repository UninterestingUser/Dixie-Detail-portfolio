"""What each contact holds, built once from the customer, apart from any
address book it is sent to (decision 0174). Quo is the only target today
(contacts.quo_target); Google Contacts may become a second one, from the
same Contact.

- A customer: first and last name, company, the mobile number labeled
  Mobile, the email, each current address on one line, and the current
  vehicles joined with semicolons.
- A second contact: the name split into first and last at the last space,
  a role ("Spouse of Pat Example", or "Second contact for Pat Example"),
  the customer's company, their own number, and the customer's current
  addresses and vehicles. No email.
- Both: the key, which is the externalId ("customer:12" or
  "second-contact:5"), and the customer's page in the control app.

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


def page_url(customer_id):
    base = control_app_base()
    url = base + reverse("customer", args=[customer_id]) if base else ""
    return url if len(url) < SOURCE_URL_MAX else ""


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


def for_customer(customer, addresses=None, vehicles=None):
    if addresses is None:
        addresses, vehicles = shared_parts(customer)
    return Contact(
        key=customer_key(customer.pk), kind="customer", record_id=customer.pk, customer_id=customer.pk,
        first_name=customer.first_name.strip(), last_name=customer.last_name.strip(), company=customer.company.strip(),
        phone=customer.mobile or "", email=customer.email.strip(), addresses=addresses, vehicles=vehicles,
        source_url=page_url(customer.pk),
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
        first_name=first, last_name=last, company=customer.company.strip(), role=role, phone=contact.phone or "",
        addresses=addresses, vehicles=vehicles, source_url=page_url(customer.pk),
    )


def contacts_of(customer):
    """[Contact] for the customer and each second contact; [] for a test
    record."""
    if customer.is_test:
        return []
    addresses, vehicles = shared_parts(customer)
    found = [for_customer(customer, addresses, vehicles)]
    for contact in customer.second_contacts.order_by("pk"):
        found.append(for_second_contact(contact, customer, addresses, vehicles))
    return found


def contacts_of_id(customer_id):
    customer = Customer.objects.filter(pk=customer_id).first()
    return customer, (contacts_of(customer) if customer else [])
