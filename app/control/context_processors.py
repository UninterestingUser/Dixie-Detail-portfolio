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
    """The tabs, the one this screen belongs to, and the Alerts badge's
    count, worked out only when a page's tab bar shows it."""
    from . import action_items
    from .tabs import TABS, tab_for

    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)

    def alerts_count():
        return action_items.count(user) if user is not None and user.is_authenticated else 0

    return {"tabs": TABS, "current_tab": tab_for(match.url_name if match else None), "alerts_count": alerts_count}
