"""The five tabs along the bottom of the control app (docs/guides/control-app-ui.md),
and which tab each screen belongs to, so its tab shows as the current one."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tab:
    key: str
    label: str
    url_name: str
    # Its Material Symbol in control/icons/nav-icons.svg.
    icon: str


TABS = (
    Tab("schedule", "Schedule", "schedule", "calendar_month"),
    Tab("customers", "Customers", "customers", "group"),
    Tab("price", "Price", "price", "sell"),
    Tab("alerts", "Alerts", "alerts", "notifications"),
    Tab("admin", "Admin", "settings", "settings"),
)

# Each screen by the start of its URL name; the longest match wins.
SCREENS = {
    "schedule": [
        "schedule", "appointment", "payment-", "calendar-flag", "open-times", "check-availability", "availability-",
        "notification-act",
    ],
    "customers": ["customer", "vehicle-new", "vehicle-edit", "vehicle-active", "address-", "price-rule-"],
    "price": [
        "price", "pricebook", "catalog", "model-override", "third-row", "override-clear", "decision-clear",
        "rule", "vehicle-class", "review-queue", "review-act", "differences", "difference-act", "retired-act",
        "approvals", "approval-act", "gift-card",
    ],
    "alerts": [
        "alerts", "requests", "quote-request", "quote-photo", "time-request", "second-vehicle", "customer-match", "alert-",
        "unmatched-payments", "unpaid-jobs", "charge-", "wait-pass", "quo-match",
    ],
    "admin": [
        "settings", "account", "sign-in-lockout", "notification", "location-settings", "texts-settings",
        "text-template", "preparation-note", "message-", "sales-tax", "rate-", "state-rate",
        "scheduling-", "date-exception", "staff", "services", "service", "authorization", "site-review",
        "time-on-site", "payment-settings", "quo-contacts",
    ],
}


def tab_for(url_name):
    """The tab key a screen's URL name belongs to, or None."""
    if not url_name:
        return None
    best, length = None, 0
    for key, starts in SCREENS.items():
        for start in starts:
            if url_name.startswith(start) and len(start) > length:
                best, length = key, len(start)
    return best
