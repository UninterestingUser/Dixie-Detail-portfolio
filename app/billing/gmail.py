"""The Gmail API client (decision 0203): the two calls that send a receipt
email from the owner's Google account.

- POST https://oauth2.googleapis.com/token: a short-lived access token for
  the refresh token GMAIL_SEND_REFRESH_TOKEN, which tools/gmail-sign-in.py
  makes, with the client GOOGLE_OAUTH_CLIENT_ID and its secret.
- POST https://gmail.googleapis.com/gmail/v1/users/me/messages/send: the
  message, whole, as base64url.

The token's one permission is gmail.send: it can send, and read nothing.
Gmail keeps the copy in the account's Sent folder. An address that doesn't
exist is not refused here: Gmail takes the message, and the bounce comes to
the account's inbox.

Nothing is tried again. Nothing here logs a token, a secret, an address or
a message. Tests replace transport.
"""

import base64
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
# Seconds for each call. Both fit in gunicorn's 30.
TIMEOUT = 10

log = logging.getLogger(__name__)


class GmailError(Exception):
    """An email that didn't go, or may not have, said for the screen."""


NOT_CONNECTED = "Gmail isn't connected."
SIGN_IN_ENDED = "Not sent: Gmail's sign-in has ended. The owner connects it again."
NO_ANSWER = "Not sent: Google didn't answer. Try again."
UNKNOWN = "Gmail didn't confirm it. Check its Sent folder before sending again."


def connected():
    """Whether all three values are set, so the app can send."""
    return all((settings.GOOGLE_OAUTH_CLIENT_ID, settings.GOOGLE_OAUTH_CLIENT_SECRET, settings.GMAIL_SEND_REFRESH_TOKEN))


def transport(url, data, headers):
    """One POST to Google: (status, parsed JSON), or an OSError when nothing
    came back. Tests replace this."""
    try:
        with urlopen(Request(url, data=data, headers=headers, method="POST"), timeout=TIMEOUT) as response:
            status, body = response.status, response.read()
    except HTTPError as error:
        status, body = error.code, error.read()
    try:
        parsed = json.loads(body or b"{}")
    except ValueError:
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def post(url, data, headers):
    """transport's answer, or (None, {}) when there was none."""
    try:
        return transport(url, data, headers)
    except (URLError, OSError) as error:
        log.warning("Gmail: no answer from %s: %s", url, type(error).__name__)
        return None, {}


def access_token():
    status, body = post(TOKEN_URL, urlencode({
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID, "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
        "refresh_token": settings.GMAIL_SEND_REFRESH_TOKEN, "grant_type": "refresh_token",
    }).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
    if status == 200 and body.get("access_token"):
        return body["access_token"]
    if status is None or status >= 500:
        raise GmailError(NO_ANSWER)
    reason = str(body.get("error", ""))[:60]
    log.warning("Gmail: no access token: %s %s", status, reason)
    if reason == "invalid_grant":
        raise GmailError(SIGN_IN_ENDED)
    raise GmailError(f"Not sent: Google refused the app's sign-in ({reason or status}).")


def send(message):
    """Send an email.message.EmailMessage. Returns Gmail's ID for it, or
    raises GmailError, which says whether it may have gone anyway."""
    if not connected():
        raise GmailError(NOT_CONNECTED)
    token = access_token()
    body = json.dumps({"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}).encode()
    status, answer = post(SEND_URL, body, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    if status == 200 and answer.get("id"):
        return str(answer["id"])
    if status is None or status < 400 or status >= 500:
        raise GmailError(UNKNOWN)
    log.warning("Gmail: refused a message: %s", status)
    if status == 401:
        raise GmailError(SIGN_IN_ENDED)
    if status == 429:
        raise GmailError("Not sent: Gmail's sending limit is reached. Try later.")
    error = answer.get("error")
    said = str(error.get("message", "") if isinstance(error, dict) else "")[:200]
    raise GmailError(f"Not sent: Gmail refused it. {said}".strip())
