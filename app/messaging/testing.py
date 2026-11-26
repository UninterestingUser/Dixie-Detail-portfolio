"""A fake Quo for the tests: it stands in for messaging.quo.transport, so no
test touches the network, and records each call. Every number and text in
the tests is made up."""

import datetime
import json
from unittest import mock

from django.utils import timezone

from . import quo, webhooks

PHONE_NUMBER_ID = "PNfake0001"


class FakeQuo:
    """Answers like Quo's API 2026-03-30. Queue answers for the next sends
    with answer(status, body) or lose(); by default a send is accepted."""

    def __init__(self):
        self.calls = []
        self.send_answers = []
        self.sent = []
        self.listed = []
        self.counter = 0

    def answer(self, status, body=None):
        self.send_answers.append((status, body or {}))

    def lose(self):
        """The next send goes to Quo but its answer never comes back."""
        self.send_answers.append(("lost", None))

    def transport(self, method, path, *, params=None, body=None):
        self.calls.append((method, path, params, body))
        if path == "/phone-numbers":
            return 200, {"data": [{"id": PHONE_NUMBER_ID, "phoneNumber": params["phoneNumber"]}], "nextCursor": None}
        if path == "/messages" and method == "GET":
            return 200, {"data": list(self.listed), "nextCursor": None}
        if path == "/messages" and method == "POST":
            if self.send_answers:
                status, answer = self.send_answers.pop(0)
                if status == "lost":
                    self.record(body)
                    raise quo.QuoError(None, "TimeoutError")
                if not 200 <= status < 300:
                    return status, answer
            return 202, {"data": self.record(body)}
        return 404, {"title": "Not Found"}

    def record(self, body):
        self.counter += 1
        message = {
            "id": f"ACfake{self.counter:04d}", "to": body["to"], "from": "+14235550100", "text": body["content"],
            "phoneNumberId": body["from"], "direction": "outgoing", "status": "sent",
        }
        self.sent.append(message)
        self.listed.insert(0, message)
        return message

    def patch(self):
        quo.phone_number_id.cache_clear()
        return mock.patch("messaging.quo.transport", side_effect=self.transport)

    @property
    def sends(self):
        return [call for call in self.calls if call[:2] == ("POST", "/messages")]


def payload(event_type, resource, context=None, link="https://my.quo.com/inbox/PNfake0001/c/CNfake0001"):
    return {
        "id": "EVfake", "apiVersion": "2026-03-30", "createdAt": "2026-12-01T13:00:00.000Z", "type": event_type,
        "data": {"resource": resource, "context": context or {}, "links": {"quo": link}},
    }


def received(text, phone="4235550142", message_id="ACin0001"):
    return payload(
        "message.received",
        {"id": message_id, "direction": "incoming", "text": text, "status": "received", "media": []},
        {"phoneNumberId": PHONE_NUMBER_ID, "conversationId": "CNfake0001", "senderIdentifier": f"+1{phone}",
         "recipientIdentifiers": ["+14235550100"]},
    )


def status_event(event_type, message_id, error_code=None):
    resource = {"id": message_id, "direction": "outgoing", "status": event_type.split(".")[1], "text": "", "media": []}
    if error_code is not None:
        resource["errorCode"] = error_code
    return payload(event_type, resource)


_ids = iter(range(1, 10**6))


def signed_headers(body, secret, webhook_id=None, timestamp=None):
    webhook_id = webhook_id or f"msg_fake{next(_ids):06d}"
    timestamp = str(timestamp if timestamp is not None else int(timezone.now().timestamp()))
    return {
        "HTTP_WEBHOOK_ID": webhook_id,
        "HTTP_WEBHOOK_TIMESTAMP": timestamp,
        "HTTP_WEBHOOK_SIGNATURE": webhooks.sign(secret, webhook_id, timestamp, body),
    }


def post_webhook(client, data, secret, **header_changes):
    body = json.dumps(data).encode()
    headers = signed_headers(body, secret)
    headers.update(header_changes)
    return client.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json", **headers)


def eastern(day, hour, minute=0):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))
