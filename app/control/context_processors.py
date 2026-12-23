"""Values every control app page needs."""

from functools import lru_cache

import yaml
from django.conf import settings


@lru_cache
def brand_colors():
    """The brand colors from data/business.yaml, the one place they are kept."""
    brand = yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())["brand"]
    return {
        "red": brand["primary_red"],
        "navy": brand["accent_navy"],
        "white": brand["white"],
        "charcoal": brand["footer_charcoal"],
    }


def brand(request):
    # The texts mode, for the banner shown whenever it isn't live (decision 0133).
    return {"brand": brand_colors(), "texts_mode": settings.TEXTS_MODE, **tab_bar(request)}


def tab_bar(request):
    """The tabs and the sidebar, the place this screen belongs to, and their
    counts, worked out only when a page shows them, and once."""
    from billing import payments

    from . import action_items
    from .tabs import ALERTS, SIDEBAR_GROUPS, TABS, place_for, tab_for

    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)
    signed_in = user is not None and user.is_authenticated
    # A view that is part of another place's flow names it: New customer, opened while booking.
    url_name = getattr(request, "place_url_name", None) or (match.url_name if match else None)
    return {
        "tabs": TABS, "alerts_place": ALERTS, "sidebar_groups": SIDEBAR_GROUPS,
        "current_tab": tab_for(url_name), "current_place": place_for(url_name),
        "alerts_count": lru_cache(lambda: action_items.count(user) if signed_in else 0),
        "unpaid_count": lru_cache(lambda: len(payments.unpaid_jobs()) if signed_in else 0),
    }
