"""Settings shared by production (dixie.settings) and development and tests
(dixie.settings_dev). Nothing here is secret or differs between the two.
"""

import os
import re
from pathlib import Path

from dixie.origins import parse_cors_origins

# The repository's data/ folder: the price matrix and the launch values the
# pricebook and scheduling read. It sits beside app/ in the repository, and
# compose.yaml and tools/run-tests.sh mount it read-only at /srv/data, beside
# the app at /srv/app.
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"

# Where import_vehicle_data caches what it downloads, so a rerun does not fetch
# again. Outside the repository: on the server, a host folder mounted here
# into the one-off container (docs/operations/importing-vehicle-data.md).
VEHICLE_DATA_CACHE_DIR = Path(os.environ.get("VEHICLE_DATA_CACHE_DIR", "/srv/vehicle-data"))

# The two Google calendars (decisions 0006 and 0098), by calendar ID, from
# .env. Not secret. Empty in development and tests, which never call Google.
GOOGLE_CALENDAR_JOBS_ID = os.environ.get("GOOGLE_CALENDAR_JOBS_ID", "")
GOOGLE_CALENDAR_TIME_OFF_ID = os.environ.get("GOOGLE_CALENDAR_TIME_OFF_ID", "")
# The service account's JSON key, a secret: dixie.settings reads it from its
# file; empty means the calendar sync is not connected.
GOOGLE_SERVICE_ACCOUNT_JSON = ""


def env_list(name):
    """A comma-separated setting from .env as a list, blanks dropped."""
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def env_int(name, default):
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


# The public API (docs/reference/public-api.md), settings from .env.
# The website's addresses, such as https://dixiedetail.com: the only origins
# a browser may call the public API from (CORS). Spaces and a trailing slash
# are trimmed; an entry that still isn't a bare https origin stops the app
# from starting (dixie/origins.py). dixie.wsgi logs the list at startup.
PUBLIC_API_CORS_ORIGINS = parse_cors_origins(os.environ.get("PUBLIC_API_CORS_ORIGINS", ""))
# How long a website quote can be booked, in minutes.
QUOTE_LIFETIME_MINUTES = env_int("QUOTE_LIFETIME_MINUTES", 120)
# Quote request photos (decision 0099): how many per request, how large each
# may be as sent, and how many days after the request is closed they are kept.
QUOTE_REQUEST_MAX_PHOTOS = env_int("QUOTE_REQUEST_MAX_PHOTOS", 6)
QUOTE_REQUEST_PHOTO_MAX_MB = env_int("QUOTE_REQUEST_PHOTO_MAX_MB", 15)
QUOTE_REQUEST_PHOTO_DAYS = env_int("QUOTE_REQUEST_PHOTO_DAYS", 90)
# Sign-in lockout (decision 0124): this many failed sign-ins for one
# username, or from one address, within the window refuses sign-ins for it
# for SIGN_IN_LOCKOUT_MINUTES, unless a manager clears it.
SIGN_IN_LOCKOUT_FAILURES = env_int("SIGN_IN_LOCKOUT_FAILURES", 5)
SIGN_IN_LOCKOUT_WINDOW_MINUTES = env_int("SIGN_IN_LOCKOUT_WINDOW_MINUTES", 15)
SIGN_IN_LOCKOUT_MINUTES = env_int("SIGN_IN_LOCKOUT_MINUTES", 15)
# Address lookup sessions (decision 0115): how many address lookups one
# session allows, and for how many minutes after it opens.
ADDRESS_LOOKUP_SESSION_LOOKUPS = env_int("ADDRESS_LOOKUP_SESSION_LOOKUPS", 10)
ADDRESS_LOOKUP_SESSION_MINUTES = env_int("ADDRESS_LOOKUP_SESSION_MINUTES", 30)
# Where the photos are kept in the app container: the host folder
# /srv/dixie-quote-photos is mounted here (compose.yaml).
# Which service this process is (decision 0123): "app" serves the control
# app over the tailnet; "public" serves only /health and /api/public/ for the
# tunnel, whatever Caddy's entrance header says.
DIXIE_SERVICE = os.environ.get("DIXIE_SERVICE", "app")
QUOTE_PHOTO_DIR = Path(os.environ.get("QUOTE_PHOTO_DIR", "/srv/quote-photos"))
# The photo worker (decision 0123): the public service writes each upload to
# the inbox and reads the worker's result from the outbox, both tmpfs volumes
# shared with the worker only. Empty (development and tests): the same decode
# runs in the app's own container. Each photo gets PHOTO_DECODE_SECONDS to
# decode; the upload waits at most PHOTO_DECODE_WAIT_SECONDS for its result,
# which leaves room for a few photos ahead of it.
PHOTO_INBOX_DIR = os.environ.get("PHOTO_INBOX_DIR", "")
PHOTO_OUTBOX_DIR = os.environ.get("PHOTO_OUTBOX_DIR", "")
PHOTO_DECODE_SECONDS = float(os.environ.get("PHOTO_DECODE_SECONDS") or 20)
PHOTO_DECODE_WAIT_SECONDS = float(os.environ.get("PHOTO_DECODE_WAIT_SECONDS") or 90)
# Mobile numbers whose website bookings and requests are marked test
# records, 10 digits each.
TEST_PHONE_NUMBERS = env_list("TEST_PHONE_NUMBERS")
# The public address api_smoke_test books through, and the Google place ID of
# a public place in the service area that it books at.
API_SMOKE_TEST_URL = os.environ.get("API_SMOKE_TEST_URL", "https://api.dixiedetail.com")
API_SMOKE_TEST_PLACE_ID = os.environ.get("API_SMOKE_TEST_PLACE_ID", "")
# Texts through Quo (docs/reference/text-messages.md, decision 0133).
# TEXTS_MODE: "off" sends nothing, "test" sends only to TEST_PHONE_NUMBERS,
# "live" sends to every customer who passes the other checks. Anything else
# stops the app from starting. Quiet hours, Eastern, as HH:MM: texts the
# system sends by itself wait from TEXTS_QUIET_START until TEXTS_QUIET_END.
# QUO_FROM_NUMBER is the business number in Quo, 10 digits; empty means
# nothing is sent and queued texts wait.
TEXTS_MODES = ("off", "test", "live")
TEXTS_MODE = os.environ.get("TEXTS_MODE", "").strip().lower() or "test"
if TEXTS_MODE not in TEXTS_MODES:
    raise ValueError(f"TEXTS_MODE must be off, test or live, not {TEXTS_MODE!r}")
TEXTS_QUIET_START = os.environ.get("TEXTS_QUIET_START", "").strip() or "20:00"
TEXTS_QUIET_END = os.environ.get("TEXTS_QUIET_END", "").strip() or "08:00"
QUO_FROM_NUMBER = "".join(ch for ch in os.environ.get("QUO_FROM_NUMBER", "") if ch.isdigit())
if QUO_FROM_NUMBER and len(QUO_FROM_NUMBER) != 10:
    raise ValueError("QUO_FROM_NUMBER must be 10 digits, such as 4235550100")
# Quo's Android app (decision 0149): the control app's call and text buttons
# name it, so on Android they open Quo, not the app chooser. Not secret.
QUO_ANDROID_PACKAGE = os.environ.get("QUO_ANDROID_PACKAGE", "").strip() or "com.openphone"
if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+", QUO_ANDROID_PACKAGE):
    raise ValueError("QUO_ANDROID_PACKAGE must be an Android package name, such as com.openphone")
# The Google account whose Gmail the control app's Email buttons open on a
# computer (decision 0190). Not secret. Empty: the browser's first account.
GMAIL_ACCOUNT = os.environ.get("GMAIL_ACCOUNT", "").strip()
if GMAIL_ACCOUNT and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", GMAIL_ACCOUNT):
    raise ValueError("GMAIL_ACCOUNT must be an email address, such as owner@example.com")
# Receipts emailed through the Gmail API (decision 0203): the OAuth client's
# ID, not secret, and its two secrets, which only production settings read.
# Without all three, Email opens Gmail with the plain text instead.
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_OAUTH_CLIENT_SECRET = ""
GMAIL_SEND_REFRESH_TOKEN = ""
# The Google review link the review request gives (decision 0136). Not
# secret; the business profile's link, also in data/business.yaml.
GOOGLE_REVIEW_URL = os.environ.get("GOOGLE_REVIEW_URL", "").strip() or "https://g.page/r/CZe2__zuD68oEBM/review"
if not GOOGLE_REVIEW_URL.startswith("https://"):
    raise ValueError("GOOGLE_REVIEW_URL must start with https://")
# Customer contacts in Quo (customer-contacts-in-quo.md, decision 0174): off
# sends nothing to Quo's contacts; on lets the calendar worker push them.
# Off by default. Anything but off or on stops the app from starting.
QUO_CONTACTS_SYNC = os.environ.get("QUO_CONTACTS_SYNC", "").strip().lower() or "off"
if QUO_CONTACTS_SYNC not in ("off", "on"):
    raise ValueError(f"QUO_CONTACTS_SYNC must be off or on, not {QUO_CONTACTS_SYNC!r}")
# Quo's secrets: dixie.settings reads them from their files. The API key is
# mounted only in the calendar worker, which sends; the webhook secret only
# in the public service, which takes Quo's webhooks. Empty: nothing is sent,
# and every webhook is refused.
QUO_API_KEY = ""
QUO_WEBHOOK_SECRET = ""
# Push notifications (decision 0140). The public key is not secret: the
# control app gives it to each browser that turns notifications on, and
# the calendar worker sends with it. The private key is a Bitwarden secret
# that dixie.settings reads from its file, in the calendar worker only.
# tools/vapid-keys.sh makes the pair. Empty: no device can turn
# notifications on, and nothing is sent.
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = ""
# The control app's Google Maps browser key (decision 0168), for the address
# suggestions on its address screens. Not secret: browsers see it, and
# Google Cloud restricts it to the control app's address and Places API
# (New). Empty: the screens take typed addresses only.
GOOGLE_MAPS_CONTROL_KEY = os.environ.get("GOOGLE_MAPS_CONTROL_KEY", "").strip()
# The state's sales tax rate service (billing/tax_rates.py, decision 0173):
# an ArcGIS map service, the layer or table in it that lists each area's
# rate, and the names of the four fields read from it. Not secret. Each
# empty for today's service. `python manage.py tax_rate_source` tests them.
TAX_RATES_SERVICE_URL = (
    os.environ.get("TAX_RATES_SERVICE_URL", "").strip()
    or "https://tnmap.tn.gov/arcgis/rest/services/COMMUNITY/REVENUE_TAX_RATE_BOUNDARIES/MapServer"
).rstrip("/")
TAX_RATES_LAYER = os.environ.get("TAX_RATES_LAYER", "").strip() or "0"
TAX_RATES_FIELD_CODE = os.environ.get("TAX_RATES_FIELD_CODE", "").strip() or "SITUS"
TAX_RATES_FIELD_COUNTY = os.environ.get("TAX_RATES_FIELD_COUNTY", "").strip() or "COUNTY"
TAX_RATES_FIELD_CITY = os.environ.get("TAX_RATES_FIELD_CITY", "").strip() or "CITY"
TAX_RATES_FIELD_RATE = os.environ.get("TAX_RATES_FIELD_RATE", "").strip() or "TAXRATE"
# Payments (decisions 0144 and 0145). PAYMENTS_LIVE stays off until the
# launch: Stripe payments still arrive and are listed, but an unmatched one
# never goes on Alerts or sends a push, and none is matched or
# suggested to an imported job. PAY_LINK_BASE is where the short pay links
# point, the public door's own address. Stripe's secrets: dixie.settings
# reads them from their files, in the public service only, which makes
# Checkout sessions and takes Stripe's webhooks. Empty: the pay link says
# it can't open the payment page, and every webhook is refused.
PAYMENTS_LIVE = os.environ.get("PAYMENTS_LIVE", "").strip().lower() in ("1", "true", "yes", "on")
PAY_LINK_BASE = (os.environ.get("PAY_LINK_BASE", "").strip() or "https://api.dixiedetail.com").rstrip("/")
if not PAY_LINK_BASE.startswith("https://"):
    raise ValueError("PAY_LINK_BASE must start with https://")
STRIPE_SECRET_KEY = ""
STRIPE_WEBHOOK_SECRET = ""
# Requests a visitor address may make per window, by kind (public-api.md).
# Fixed here rather than in .env: changing them is a code review.
PUBLIC_API_RATE_LIMITS = {
    # kind: (requests, window in minutes)
    "read": (600, 10),
    "quote": (120, 10),
    "address": (30, 10),
    "lookup_session": (10, 60),
    "booking": (10, 60),
    "quote_request": (6, 60),
    "upload_session": (10, 60),
    "photo": (60, 60),
    # Replayed offline requests all come from Cloudflare, and are signed.
    "offline": (600, 10),
    # Quo's and Stripe's webhooks all come from them, and are signed (decisions 0133 and 0144).
    "webhook": (600, 10),
    # Opening a pay link makes a Stripe Checkout session (decision 0144); a
    # receipt page counts with it (decision 0190).
    "pay": (20, 10),
}
# Secrets: dixie.settings reads them from their files. Empty means the
# Turnstile check fails, so nothing is booked, and offline requests are
# refused.
TURNSTILE_SECRET_KEY = ""
OFFLINE_REQUESTS_SIGNING_KEY = ""
CLOUDFLARE_PAGES_DEPLOY_HOOK = ""

INSTALLED_APPS = [
    # Before django.contrib.auth, for its own createsuperuser (decision 0166).
    "core",
    # The Django admin, for superusers only (decision 0046).
    "dixie.apps.SuperuserAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "simple_history",
    "control",
    "customers",
    "vehicles",
    "pricebook",
    "promotions",
    "appointments",
    "billing",
    "staff",
    "bookkeeping",
    "marketing",
    "messaging",
    "importer",
    "geo",
    "scheduling",
    "calendars.apps.CalendarsConfig",
    "publicapi",
    "notifications",
    "contacts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.PublicEntranceMiddleware",
    # The requests-only switch (decision 0128), before anything else reads
    # the request.
    "publicapi.site_mode.RequestsOnlyMiddleware",
    # After the entrance check, so the public door never serves static files.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page needs a signed-in user unless its view says otherwise
    # (decision 0052).
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Records the signed-in user on change history (decision 0050).
    "simple_history.middleware.HistoryRequestMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "control.context_processors.brand",
            ],
        },
    }
]

# Static files are served by the app itself through WhiteNoise, straight from
# each app's static/ folder, so the read-only container needs no collect step
# (decision 0068).
STATIC_URL = "/static/"
WHITENOISE_USE_FINDERS = True

# Sign-in (decision 0052).
LOGIN_URL = "sign-in"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "sign-in"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Uploads larger than this go to a temporary file in /tmp (memory in the
# container) instead of process memory. Photos are capped by
# QUOTE_REQUEST_PHOTO_MAX_MB before Django reads them (publicapi.photos).
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440

# HTTPS behind tailscale serve and Caddy (decision 0068). tailscale serve ends
# HTTPS and hands the request to Caddy's control-app port, which sets
# X-Forwarded-Proto to https; Caddy's public port sets it from its own plain
# HTTP connection. Only Caddy can reach the app, so the header can be trusted.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True


def trusted_origins(hosts):
    """The HTTPS origins forms may be posted from: each allowed host name
    except the server's own local names, which are only used for checks."""
    return [f"https://{host}" for host in hosts if host not in ("localhost", "127.0.0.1")]

ROOT_URLCONF = "dixie.urls"
WSGI_APPLICATION = "dixie.wsgi.application"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
