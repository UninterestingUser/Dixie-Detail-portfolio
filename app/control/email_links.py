"""Email links in the control app (decision 0190): a link opens a message
already filled in, and the person sends it. The one email the app sends
itself is a receipt, once Gmail is connected (billing.gmail, decision 0203).

- On a phone, a mailto: link, which opens the phone's mail app.
- On a computer, Gmail's compose screen in a new tab, in the account named
  by GMAIL_ACCOUNT when it is set.

A mail app or browser may cut a very long link short, so a whole link stays
under LONGEST characters: compose_url takes the bodies to try, the fullest
first, and uses the first that fits.
"""

import re
from urllib.parse import quote

from django.conf import settings

LONGEST = 2000
PHONE = re.compile(r"Android|iPhone|iPad|iPod|Mobi")
GMAIL = "https://mail.google.com/mail/?view=cm&fs=1"


def is_phone(request):
    """Whether the page goes to a phone or tablet, from its User-Agent."""
    return request is not None and bool(PHONE.search(request.headers.get("User-Agent", "")))


def encode(text):
    return quote(text, safe="")


def mailto(to, subject, body):
    # Line breaks in a mailto: link are CRLF (RFC 6068).
    parts = [f"{name}={encode(text)}" for name, text in (("subject", subject), ("body", body.replace("\n", "\r\n"))) if text]
    return f"mailto:{quote(to, safe='@')}" + (f"?{'&'.join(parts)}" if parts else "")


def gmail(to, subject, body):
    parts = [("authuser", settings.GMAIL_ACCOUNT), ("to", to), ("su", subject), ("body", body)]
    return GMAIL + "".join(f"&{name}={encode(text)}" for name, text in parts if text)


def compose_url(request, to="", subject="", bodies=("",)):
    """The link that opens a message to to, with the subject and the first
    of bodies that keeps the link under LONGEST."""
    build = mailto if is_phone(request) else gmail
    url = ""
    for body in bodies:
        url = build(to, subject, body)
        if len(url) < LONGEST:
            break
    return url
