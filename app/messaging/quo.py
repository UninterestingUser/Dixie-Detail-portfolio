"""The Quo API client (Quo's API version 2026-03-30, read 2026-11-25):
sending a text, finding the business number's Quo ID, and asking whether a
text went after an answer that was lost.

- https://api.quo.com, every request with the header Quo-Api-Version and
  the key, as is, in Authorization (Bitwarden secret QUO_API_KEY).
- POST /messages sends: {"from": the number's ID (PN…), "to": ["+1…"],
  "content": the text}; 202 with the message under "data" (its ID is AC…).
- Quo has no idempotency key. A send that got no answer, or a server error,
  may still have gone, so it is never simply repeated: find_sent asks
  GET /messages for an outgoing text to the same number with the same words
  since the attempt began (messaging.outbox).
- 10 requests a second per key. A 429 is retried here twice, after one and
  then two seconds; anything longer waits in the outbox.

Nothing here logs a text's body or a phone number. Tests replace transport.
"""

import datetime
import json
import random
import time
from dataclasses import dataclass
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

BASE_URL = "https://api.quo.com"
API_VERSION = "2026-03-30"
# Seconds for each call: Quo answers a send at once (202) and delivers later.
TIMEOUT = 10
# A 429 is tried again this many times here, waiting 1 s, then 2 s, plus jitter.
RATE_LIMIT_RETRIES = 2


class QuoError(Exception):
    """A call to Quo that didn't succeed.

    status is the HTTP status, or None when there was no answer (a timeout
    or a dropped connection). title is Quo's own short reason, such as
    "User Opted Out"; never the text or the number.
    """

    def __init__(self, status, title=""):
        self.status, self.title = status, title
        super().__init__(f"Quo answered {status}: {title}" if status else f"No answer from Quo: {title}")

    @property
    def lost(self):
        """No answer, or a server error: the call may or may not have worked."""
        return self.status is None or self.status >= 500

    @property
    def rate_limited(self):
        return self.status == 429

    @property
    def opted_out(self):
        return self.status == 400 and "opted out" in self.title.lower()


@dataclass
class Sent:
    message_id: str
    status: str


def e164(digits):
    return f"+1{digits}"


def transport(method, path, *, params=None, body=None):
    """One HTTP call to Quo: (status, parsed JSON or {}). Tests replace this."""
    url = BASE_URL + path + (f"?{urlencode(params, doseq=True)}" if params else "")
    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "Authorization": settings.QUO_API_KEY,
        "Quo-Api-Version": API_VERSION,
        "Accept": "application/json",
        "User-Agent": "dixie-detail/1.0",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, data=data, method=method, headers=headers), timeout=TIMEOUT) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else {})
    except HTTPError as error:
        try:
            answer = json.loads(error.read() or b"{}")
        except ValueError:
            answer = {}
        return error.code, answer
    except (URLError, TimeoutError, OSError) as error:
        raise QuoError(None, type(error).__name__) from error


def call(method, path, *, params=None, body=None):
    """transport, with the 429 retries; raises QuoError for anything but 2xx."""
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        status, answer = transport(method, path, params=params, body=body)
        if 200 <= status < 300:
            return answer
        if status != 429 or attempt == RATE_LIMIT_RETRIES:
            title = (answer.get("title") or answer.get("message") or "") if isinstance(answer, dict) else ""
            raise QuoError(status, str(title)[:120])
        time.sleep(2 ** attempt + random.random() / 4)
    raise AssertionError("unreachable")


@lru_cache(maxsize=4)
def phone_number_id(digits):
    """Quo's ID (PN…) for the business number, which a send names as its
    "from". Asked once per process."""
    answer = call("GET", "/phone-numbers", params={"phoneNumber": e164(digits)})
    for number in answer.get("data") or []:
        if number.get("phoneNumber") == e164(digits) and number.get("id"):
            return number["id"]
    raise QuoError(404, "The business number isn't in this Quo workspace")


def send(to_digits, content):
    """Send one text from QUO_FROM_NUMBER. Returns Sent, or raises QuoError."""
    sender = phone_number_id(settings.QUO_FROM_NUMBER)
    answer = call("POST", "/messages", body={"from": sender, "to": [e164(to_digits)], "content": content})
    data = answer.get("data") or {}
    if not data.get("id"):
        raise QuoError(None, "Quo's answer had no message ID")
    return Sent(data["id"], data.get("status", ""))


def find_sent(to_digits, content, since):
    """The ID of an outgoing text to this number with exactly these words,
    created after since, or None. For a send whose answer was lost."""
    sender = phone_number_id(settings.QUO_FROM_NUMBER)
    params = {
        "phoneNumberId": sender,
        "direction": "outgoing",
        "to[all]": e164(to_digits),
        "createdAt[gt]": since.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "limit": 50,
    }
    answer = call("GET", "/messages", params=params)
    for message in answer.get("data") or []:
        if message.get("text") == content and message.get("id"):
            return message["id"]
    return None
