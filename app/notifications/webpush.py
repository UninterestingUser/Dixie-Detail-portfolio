"""Web Push (decision 0140): one encrypted message to one browser's push
service, signed with the business's VAPID key.

- Encryption is RFC 8291's aes128gcm (with RFC 8188's record format): a new
  P-256 key and salt for every message, the browser's p256dh key and auth
  secret from its subscription, one record of at most RECORD_SIZE octets.
  The test checks it against RFC 8291's Appendix A example.
- VAPID is RFC 8292: a JWT signed with ES256 by VAPID_PRIVATE_KEY (a
  Bitwarden secret, in the calendar worker only), sent with the public key
  VAPID_PUBLIC_KEY (a setting, which the browser subscribed with).
- A 404 or 410 from the push service means the subscription is gone (the
  browser unsubscribed, or the app was uninstalled); the caller removes it.

Both keys are base64url without padding: the private key is the 32-octet
scalar, the public key the 65-octet uncompressed point, as most Web Push
libraries and tools/vapid-keys.sh write them. Nothing here logs a key, an
endpoint or a message. Tests replace transport.
"""

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# One record holds the whole message: push services take at least 4096
# octets of body, and every payload here is far smaller.
RECORD_SIZE = 4096
# The most a payload may be, before encryption: the record less its
# header (86 octets), the padding delimiter and the 16-octet tag.
MAX_PAYLOAD = 3993
# A VAPID token lasts 12 hours; RFC 8292 allows up to 24.
TOKEN_LIFETIME = 12 * 60 * 60
TIMEOUT = 10

# The push services a subscription may point at: Chrome's (also used by
# Edge on Android and most Chromium browsers), Firefox's, Edge's on Windows
# and Safari's. The worker posts only to these, whatever a browser sends.
PUSH_SERVICES = ("fcm.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")


class VapidKeyError(ValueError):
    """A VAPID key that isn't a P-256 key in the expected form."""


def b64decode(text):
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def public_bytes(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def private_key(text):
    """The VAPID private key from its base64url form."""
    try:
        raw = b64decode(text)
    except ValueError as error:
        raise VapidKeyError("VAPID_PRIVATE_KEY isn't base64url") from error
    if len(raw) != 32:
        raise VapidKeyError("VAPID_PRIVATE_KEY isn't a 32-octet P-256 key")
    try:
        return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
    except ValueError as error:
        raise VapidKeyError("VAPID_PRIVATE_KEY isn't a P-256 key") from error


def browser_key(text):
    """A subscription's p256dh: a P-256 public key, uncompressed."""
    raw = b64decode(text)
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError("not an uncompressed P-256 key")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    return raw


def key_problem(private_text, public_text):
    """Why the two VAPID keys can't send, or "" when they can."""
    if not private_text:
        return "No VAPID_PRIVATE_KEY in the calendar worker."
    if not public_text:
        return "VAPID_PUBLIC_KEY isn't set."
    try:
        key = private_key(private_text)
    except VapidKeyError as error:
        return str(error) + "."
    try:
        public = b64decode(public_text)
    except ValueError:
        return "VAPID_PUBLIC_KEY isn't base64url."
    if public != public_bytes(key):
        return "VAPID_PUBLIC_KEY isn't the public half of VAPID_PRIVATE_KEY."
    return ""


def allowed_endpoint(endpoint):
    """An https URL at a known push service."""
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.port not in (None, 443):
        return False
    return any(host == service or (service.startswith(".") and host.endswith(service)) for service in PUSH_SERVICES)


def hkdf(salt, ikm, info, length):
    """HKDF-SHA256 with a single block, as RFC 8291 uses it."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(plaintext, ua_public, auth_secret, *, as_private=None, salt=None):
    """The aes128gcm body for one message (RFC 8291 section 3)."""
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_public = public_bytes(as_private)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_key)
    ikm = hkdf(auth_secret, ecdh_secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    # The last (and only) record ends with the delimiter 0x02 and no padding.
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public
    return header + ciphertext


def vapid_header(endpoint, private_text, public_text, subject, now=None):
    """The Authorization header for a push to this endpoint (RFC 8292)."""
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now or time.time()) + TOKEN_LIFETIME, "sub": subject}
    signing_input = (
        b64encode(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        + "." + b64encode(json.dumps(claims, separators=(",", ":")).encode())
    )
    der = private_key(private_text).sign(signing_input.encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"vapid t={signing_input}.{b64encode(signature)}, k={public_text.strip()}"


@dataclass
class Result:
    status: int | None
    # Short, from the push service or the connection; never the endpoint.
    reason: str = ""

    @property
    def ok(self):
        return self.status is not None and 200 <= self.status < 300

    @property
    def gone(self):
        """The subscription no longer exists: remove it."""
        return self.status in (404, 410)


def transport(endpoint, body, headers):
    """One POST to a push service: Result. Tests replace this."""
    request = Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - endpoint checked by allowed_endpoint
            return Result(response.status)
    except HTTPError as error:
        return Result(error.code, error.reason or "")
    except (URLError, TimeoutError, OSError) as error:
        return Result(None, type(error).__name__)


def send(subscription, payload, *, private_text, public_text, subject, ttl, urgency="normal"):
    """Encrypt payload (a dict) for one subscription and post it: Result."""
    if not allowed_endpoint(subscription.endpoint):
        return Result(None, "Not a known push service")
    plaintext = json.dumps(payload, separators=(",", ":")).encode()
    if len(plaintext) > MAX_PAYLOAD:
        raise ValueError("Push payload too long")
    body = encrypt(plaintext, browser_key(subscription.p256dh), b64decode(subscription.auth))
    headers = {
        "Authorization": vapid_header(subscription.endpoint, private_text, public_text, subject),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(int(ttl)),
        "Urgency": urgency,
    }
    return transport(subscription.endpoint, body, headers)
