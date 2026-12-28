"""Where each control app screen lives (docs/guides/control-app-ui.md,
decision 0176): the tabs along the bottom on a phone, the sidebar that takes
their place from 1000 px, and which place each screen marks as the current
one."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Place:
    key: str
    label: str
    url_name: str
    # Its Material Symbol in control/icons/nav-icons.svg.
    icon: str
    # The tab it is under on a phone; "" for Alerts, which is the bell.
    tab: str = ""


# More's icon in the sidebar is a gear.
TABS = (
    Place("today", "Today", "today", "today", "today"),
    Place("schedule", "Schedule", "schedule", "calendar_month", "schedule"),
    Place("book", "Book", "check-availability", "add", "book"),
    Place("customers", "Customers", "customers", "group", "customers"),
    Place("more", "More", "settings", "menu", "more"),
)
ALERTS = Place("alerts", "Alerts", "alerts", "notifications")
# The sidebar's own groups: screens that are under More on a phone.
SIDEBAR_GROUPS = (
    ("Money", (
        Place("unpaid", "Unpaid", "unpaid-jobs", "receipt", "more"),
        Place("stripe", "Stripe payments", "unmatched-payments", "credit_card", "more"),
        Place("gift-cards", "Gift cards", "gift-cards", "redeem", "more"),
    )),
    ("Pricing", (
        Place("pricebook", "Pricebook", "pricebook", "book", "more"),
        Place("vehicles", "Vehicles", "catalog", "directions_car", "more"),
    )),
)
PLACES = {place.key: place for place in (*TABS, ALERTS, *(place for _, places in SIDEBAR_GROUPS for place in places))}

# Each screen by the start of its URL name; the longest match wins.
SCREENS = {
    "today": ["today"],
    "schedule": ["schedule", "appointment", "payment-", "receipt-", "calendar-flag", "notification-act"],
    "book": ["open-times", "check-availability", "availability-", "appointment-new", "appointment-price-new"],
    "customers": ["customer", "vehicle-new", "vehicle-edit", "vehicle-active", "address-", "price-rule-"],
    "alerts": ["alerts", "requests", "quote-request", "quote-photo", "time-request", "second-vehicle", "customer-match", "alert-", "quo-match"],
    "unpaid": ["unpaid-jobs"],
    "stripe": ["unmatched-payments", "charge-", "wait-pass"],
    "gift-cards": ["gift-card"],
    "pricebook": ["pricebook"],
    "vehicles": [
        "catalog", "model-override", "third-row", "override-clear", "decision-clear", "rule", "vehicle-class",
        "review-queue", "review-act", "differences", "difference-act", "retired-act", "approvals", "approval-act",
    ],
    "more": [
        "settings", "account", "price", "promotion", "sign-in-lockout", "notification", "location-settings", "texts-settings",
        "text-template", "preparation-note", "message-", "sales-tax", "rate-", "state-rate",
        "scheduling-", "date-exception", "staff", "services", "service", "authorization", "site-review",
        "time-on-site", "payment-settings", "quo-contacts", "opens-on",
    ],
}


def place_for(url_name):
    """The key of the place a screen's URL name belongs to, or None."""
    if not url_name:
        return None
    best, length = None, 0
    for key, starts in SCREENS.items():
        for start in starts:
            if url_name.startswith(start) and len(start) > length:
                best, length = key, len(start)
    return best


def tab_for(url_name):
    """The key of the tab a screen is under on a phone, or None: a screen
    under Alerts marks the bell instead."""
    key = place_for(url_name)
    return (PLACES[key].tab or None) if key else None
