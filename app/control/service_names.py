"""Short names for services on chips, to show only: the price book's names
are what is stored and what customers read. In the order the chips take."""

SHORT_NAMES = {
    "Full Detail": "Full Detail",
    "Interior Only": "Interior",
    "Exterior Only": "Exterior",
    "1-Step Paint Correction": "1-Step",
    "2-Step Paint Correction": "2-Step",
    "Motorcycle Detail": "Motorcycle",
    "Monthly Maintenance": "Monthly",
    "Quarterly Maintenance": "Quarterly",
    "Carpet Extraction": "Carpet",
    "Seat Extraction": "Seats",
    "Headlight Restoration": "Headlights",
}
ORDER = {name: place for place, name in enumerate(SHORT_NAMES)}


def short_name(service):
    name = str(service)
    return SHORT_NAMES.get(name, name)


def in_order(services):
    """Services as the chips list them; one without a short name comes last."""
    return sorted(services, key=lambda service: (ORDER.get(service.name, len(ORDER)), service.name))
