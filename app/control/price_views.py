"""The old price check's address (decision 0155). Price & book has it now
(availability_views, decision 0180)."""

from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_safe


@require_safe
def price(request):
    """Price & book, with the same choices."""
    query = request.META.get("QUERY_STRING", "")
    return redirect(reverse("check-availability") + (f"?{query}" if query else ""))
