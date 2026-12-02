"""Call and text links in the control app (decision 0149).

On Android, a link opens Quo directly, not the system's app chooser, and
the phone's default apps stay as they are. It is an Android intent URL that
names Quo's package (the setting QUO_ANDROID_PACKAGE), which Chrome on
Android opens in that app:

- a call: android.intent.action.DIAL on tel:+1XXXXXXXXXX, which Quo takes as
  a phone's calling app. Quo opens with the number in its dialer.
- a text: Quo's own link for a conversation, openphone://message, with the
  number, the business number as "from" (QUO_FROM_NUMBER) and any message
  to start with. Quo documents no sms: handling on Android, so an sms:
  intent would not reach it.

Without Quo installed, Chrome follows the link's S.browser_fallback_url. It
accepts only an http or https fallback and drops any other, so a tel: or
sms: fallback would leave the Play Store instead. The fallback is the
control app's /phone/ page with the plain tel: or sms: link after the "#",
which the browser never sends to the server, so no number or message lands
in a log. The page opens that link, and shows it as a button in case the
browser wants a tap (views.phone_fallback, app.js).

Off Android, intent URLs don't work, so a browser that isn't Android's gets
plain tel: and sms: links.
"""

import re
from urllib.parse import quote

from django.conf import settings
from django.urls import reverse

DIAL = "android.intent.action.DIAL"
# What the /phone/ page will open: a plain link as built here, nothing else.
PLAIN = re.compile(r"(tel:\+1\d{10}|sms:\+1\d{10}(\?&body=[^#]*)?)")


def is_android(request):
    """Whether the page goes to a browser on Android, from its User-Agent."""
    return request is not None and "Android" in request.headers.get("User-Agent", "")


def e164(number):
    """10 stored digits as +1XXXXXXXXXX."""
    return f"+1{number}"


def tel_url(number):
    return f"tel:{e164(number)}"


def sms_url(number, body=""):
    return f"sms:{e164(number)}" + (f"?&body={quote(body, safe='')}" if body else "")


def fallback_url(request, plain):
    """The /phone/ page, on this host, carrying plain after the "#"."""
    return request.build_absolute_uri(reverse("phone-fallback")) + "#" + quote(plain, safe="")


def intent_url(data, *, scheme, fallback, action=""):
    """An Android intent URL for Quo: data is the part after the scheme, as
    in "+14235550142" for tel:+14235550142 or "//message?…" for
    openphone://message?…"""
    parts = [f"scheme={scheme}"]
    if action:
        parts.append(f"action={action}")
    parts += [f"package={settings.QUO_ANDROID_PACKAGE}", f"S.browser_fallback_url={quote(fallback, safe='')}", "end"]
    return f"intent:{data}#Intent;" + ";".join(parts)


def call_url(number, request=None):
    """A link that calls number: Quo's dialer on Android."""
    if not is_android(request):
        return tel_url(number)
    return intent_url(e164(number), scheme="tel", action=DIAL, fallback=fallback_url(request, tel_url(number)))


def text_url(number, body="", request=None):
    """A link that opens a text to number, starting with body: Quo's
    conversation on Android."""
    if not is_android(request):
        return sms_url(number, body)
    query = f"number={quote(e164(number), safe='')}"
    if settings.QUO_FROM_NUMBER:
        # 10 digits, as in Quo's own example of "from".
        query += f"&from={settings.QUO_FROM_NUMBER}"
    if body:
        query += f"&text={quote(body, safe='')}"
    return intent_url(f"//message?{query}", scheme="openphone", fallback=fallback_url(request, sms_url(number, body)))
