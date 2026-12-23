"""Customers, their second contacts, service addresses and text consents."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from simple_history.models import HistoricalRecords

from core.fields import PhoneField, format_phone, phone_check


class Customer(models.Model):
    """A person or company the business works for."""

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    company = models.CharField(max_length=150, blank=True)
    # Some imported customers have no number; they are kept (data-migration.md).
    mobile = PhoneField(blank=True, db_index=True)
    email = models.EmailField(blank=True)
    source = models.CharField(
        max_length=100, blank=True, help_text="Where the customer came from, such as a referral."
    )
    notes = models.TextField(blank=True)
    # The Baserow row this customer was imported from (decision 0051).
    baserow_id = models.PositiveIntegerField(null=True, blank=True, unique=True)
    # A test record (public-api.md): made by api_smoke_test or from a number
    # in TEST_PHONE_NUMBERS, kept out of reports and the Jobs calendar, and
    # removed by delete_test_records.
    is_test = models.BooleanField("test record", default=False, db_default=False)
    # Off for a customer who already left a Google review: none of their
    # jobs gets an automated review request (decision 0163). Managers only.
    request_google_review = models.BooleanField("Request Google review", default=True, db_default=True)
    # On: nothing about this customer or their second contacts is sent to
    # Quo's contacts until a manager turns it off (decision 0174).
    keep_out_of_quo = models.BooleanField("Keep out of Quo", default=False, db_default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [phone_check("mobile", "customer_mobile_10_digits")]

    def __str__(self):
        return " ".join(part for part in (self.first_name, self.last_name) if part)

    @property
    def current_vehicles(self):
        """The vehicles the customer still has, the newest record first."""
        return sorted((vehicle for vehicle in self.vehicles.all() if vehicle.active), key=lambda vehicle: -vehicle.pk)

    @property
    def mobile_display(self):
        return format_phone(self.mobile)

    def has_consent(self, kind):
        """Whether the customer's latest recorded answer for this kind is yes."""
        latest = self.consents.filter(kind=kind).order_by("-recorded_at", "-id").first()
        return bool(latest and latest.granted)


class SecondContact(models.Model):
    """Another person on a customer's record, such as a spouse, with their own
    name and number. A booking under that number matches the customer."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="second_contacts")
    name = models.CharField(max_length=150)
    phone = PhoneField(db_index=True)
    relationship = models.CharField(max_length=60, blank=True)
    notes = models.TextField(blank=True)

    history = HistoricalRecords()

    class Meta:
        constraints = [phone_check("phone", "second_contact_phone_10_digits")]

    def __str__(self):
        return f"{self.name} ({self.customer})"


class Address(models.Model):
    """A place where a job is done. It sets the sales tax and the drive time.

    Its coordinates and county come from how it was verified
    (geo.verification): a Google place picked on the website; for an address
    typed in the control app, the Census Bureau's geocoder or, when that
    finds nothing, a Google address search whose answer agrees with the
    typed address; or a location the owner pasted by hand. Changing a part
    of a verified address clears the verification, so the next save
    verifies it again.
    """

    class Verification(models.TextChoices):
        GOOGLE_PLACE = "google_place", "Google place"
        CENSUS = "census", "Census geocoder"
        GOOGLE_SEARCH = "google_search", "Google address search"
        BY_HAND = "by_hand", "Location set by hand"

    # The parts that, when changed, make the address need verifying again.
    PARTS = ("line1", "line2", "city", "state", "zip_code")

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="addresses")
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    zip_code = models.CharField(max_length=10)
    county = models.CharField(max_length=100, blank=True, help_text='Without the word "County", such as Bradley.')
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    google_place_id = models.CharField(max_length=300, blank=True)
    verification = models.CharField(
        max_length=20, choices=Verification.choices, blank=True, help_text="How the address was verified; empty if it is not."
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    # Who set the location by hand; empty for the other methods. The change
    # history records who saved every change as well.
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    tax_jurisdiction = models.ForeignKey(
        "billing.TaxJurisdiction", on_delete=models.PROTECT, null=True, blank=True
    )
    # Set when the address did not match a rate boundary and took its
    # county's rate, or has no rate at all: the owner checks it before the
    # invoice goes out (sales-tax.md).
    tax_needs_check = models.BooleanField(default=False)
    tax_note = models.CharField(max_length=300, blank=True)
    approved_out_of_area = models.BooleanField(
        default=False, help_text="Outside the service area, allowed by the owner (decision 0037)."
    )
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    # Where an imported address came from, such as "customer:12", so a re-run
    # of the import updates it (decision 0051). Empty otherwise.
    import_key = models.CharField(max_length=60, unique=True, null=True, blank=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "addresses"

    def __str__(self):
        return f"{self.line1}, {self.city}, {self.state} {self.zip_code}"

    @property
    def verified(self):
        return bool(self.verification)

    @property
    def point(self):
        """(latitude, longitude), or None when the address has no coordinates."""
        if self.latitude is None or self.longitude is None:
            return None
        return (self.latitude, self.longitude)

    def clear_verification(self):
        self.verification = ""
        self.verified_at = None
        self.verified_by = None
        self.latitude = self.longitude = None
        self.google_place_id = ""
        self.county = ""
        self.tax_jurisdiction = None
        self.tax_needs_check = False
        self.tax_note = ""

    def save(self, *args, **kwargs):
        # A verified address whose parts changed, such as on a re-run of the
        # Baserow import, is no longer verified. geo.verification sets
        # _verified_now when it has just verified these parts.
        if self.pk and self.verification and not getattr(self, "_verified_now", False):
            stored = Address.objects.filter(pk=self.pk).values(*self.PARTS).first()
            if stored and any(stored[name] != getattr(self, name) for name in self.PARTS):
                self.clear_verification()
        self._verified_now = False
        super().save(*args, **kwargs)


class Consent(models.Model):
    """One recorded answer to a text consent question (text-messages.md).

    Rows are never edited: a STOP reply or a change of mind adds a new row
    with granted=False, so the consent history is kept. An answer entered
    wrongly is never deleted either: a manager adds a "Recorded by mistake"
    row (granted=False, with the reason in note), and the customer is back
    to having no answer recorded (decision 0165).
    """

    class Kind(models.TextChoices):
        APPOINTMENT = "appointment", "Appointment texts"
        FOLLOW_UP = "follow_up", "Follow-up texts"

    class Source(models.TextChoices):
        """How the customer answered (decision 0165). The control app records
        PHONE and TEXT_YES, each an answer to the current phone_question."""

        WEB_FORM = "web_form", "Website checkbox"
        PHONE = "phone", "Said yes in person or on the phone"
        # The owner texted the consent question in an existing conversation
        # and the customer replied yes.
        TEXT_YES = "text_yes", "Replied yes by text"
        # A carrier keyword the customer texted, named in wording (decision
        # 0162). Only STOP and START: START gives consent back only after one.
        TEXT_REPLY = "text_reply", "Text keyword (STOP or START)"
        IMPORT = "import", "Imported"
        # Cancels a control-app answer entered wrongly; never START's to undo.
        MISTAKE = "mistake", "Recorded by mistake"

    # The control app's methods, as a "no" answer reads.
    NO_LABELS = {Source.PHONE: "Said no in person or on the phone", Source.TEXT_YES: "Replied no by text"}

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="consents")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    granted = models.BooleanField()
    phone = PhoneField()
    source = models.CharField(max_length=20, choices=Source.choices)
    wording_version = models.CharField(max_length=40, blank=True)
    # The exact words the customer was shown, for an answer from the website
    # (data/consent-wording.yaml, by wording_version).
    wording = models.TextField(blank=True)
    recorded_at = models.DateTimeField(default=timezone.now)
    # When the customer said it, which may be earlier than when it was
    # recorded; never in the future. For the website and a keyword, the same.
    agreed_at = models.DateTimeField(default=timezone.now)
    # Who recorded it in the control app; empty for the website, a keyword
    # and answers recorded before 2026-12-08.
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The owner's note, such as "Quo thread"; for "Recorded by mistake", the reason.
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-recorded_at"]
        constraints = [phone_check("phone", "consent_phone_10_digits")]

    def __str__(self):
        answer = "yes" if self.granted else "no"
        return f"{self.customer}: {self.get_kind_display()} {answer}"

    @property
    def method(self):
        """How they answered, worded for a yes or a no."""
        if not self.granted and self.source in self.NO_LABELS:
            return self.NO_LABELS[self.source]
        return self.get_source_display()

    @property
    def is_mistake(self):
        return self.source == self.Source.MISTAKE
