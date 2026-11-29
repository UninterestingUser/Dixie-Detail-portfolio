"""Development and test settings. Every value here is made up.

Never put a real secret here (decision 0045). app/.dockerignore leaves this
file out of the production image, and tools/run-tests.sh checks that the
production image cannot import it.
"""

import base64
from pathlib import Path

from dixie.settings_base import *  # noqa: F403

SECRET_KEY = "dev-only-made-up-key-never-used-in-production"
DEBUG = True
# No Google key: development and tests never call Google. Tests replace the
# HTTP call with recorded answers (geo/test_files).
GOOGLE_MAPS_SERVER_KEY = ""
# No calendar key or calendars either: the tests use a fake Google Calendar
# (calendars.testing).
GOOGLE_SERVICE_ACCOUNT_JSON = ""
# Made-up public API values. Tests replace the Turnstile call, so this key
# is never sent anywhere. The website's development server is the only
# browser origin.
TURNSTILE_SECRET_KEY = "made-up-turnstile-secret-for-tests"
OFFLINE_REQUESTS_SIGNING_KEY = "made-up-offline-signing-key-for-tests"
PUBLIC_API_CORS_ORIGINS = ["http://localhost:4321"]
# Made-up Quo values: tests replace the call to Quo, so the key is never
# sent anywhere. The webhook secret is in Quo's form, "whsec_" and base64,
# built here so no literal looks like a real secret to a scanner.
QUO_API_KEY = "made-up-quo-api-key-for-tests"
QUO_WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"made-up-quo-webhook-secret").decode()
QUO_FROM_NUMBER = "4235550100"
# A made-up VAPID pair: the application server's example key from RFC
# 8291's Appendix A, published with the standard. Tests replace the call to
# the push service, so nothing is ever sent with it.
VAPID_PRIVATE_KEY = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
VAPID_PUBLIC_KEY = "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
TEST_PHONE_NUMBERS = ["4235550199"]
# Made-up Stripe values: tests replace every call to Stripe, so neither is
# ever sent anywhere. Built here so no literal looks like a real key.
STRIPE_SECRET_KEY = "rk_" + "test_made-up-restricted-key-for-tests"
STRIPE_WEBHOOK_SECRET = "whsec_" + "made-up-stripe-webhook-secret"
PAY_LINK_BASE = "https://api.example.com"
QUOTE_PHOTO_DIR = Path("/tmp/dixie-quote-photos")
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# The throwaway database that tools/run-tests.sh starts, which shares its
# network with the test container. The script sets the same made-up password.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "PORT": 5432,
        "NAME": "dixie",
        "USER": "dixie",
        "PASSWORD": "dixie-dev-password",
    }
}
