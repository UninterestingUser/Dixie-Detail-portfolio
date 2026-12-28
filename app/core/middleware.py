import re

from django.conf import settings
from django.http import HttpResponseNotFound

# Paths the public entrance (the Cloudflare Tunnel) may reach. Caddy enforces
# the same rule; this is the second check.
PUBLIC_PATHS = ("/health",)
PUBLIC_PREFIXES = ("/api/public/",)
# The short pay link (decision 0144) and the receipt page (decision 0190):
# /pay/ or /receipt/ and exactly one 8-character code from
# billing.payments.CODE_ALPHABET, nothing before or after. The same
# expression is in caddy/Caddyfile, and a test checks they agree.
JOB_LINK = re.compile(r"^/(pay|receipt)/[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8}$")


def is_public_path(path):
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES) or bool(JOB_LINK.fullmatch(path))


class PublicEntranceMiddleware:
    """Serve only the public paths unless the request came in over the tailnet.

    Caddy sets X-Dixie-Entrance on every request, overwriting any value the
    client sent: "tailnet" on the control-app port, "public" on the tunnel
    port. A request without the header is treated as public.

    The public service (DIXIE_SERVICE=public, decision 0123) serves the
    public paths only, whatever the header says: Caddy sends it only the
    tunnel's requests, and this is the second check.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        entrance = request.headers.get("X-Dixie-Entrance", "public")
        if settings.DIXIE_SERVICE == "public":
            entrance = "public"
        if entrance != "tailnet" and not is_public_path(request.path_info):
            return HttpResponseNotFound()
        return self.get_response(request)
