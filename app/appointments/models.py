"""Appointments, their line snapshots and repeating series. Closed days are
scheduling settings (scheduling.models.DateException)."""

import datetime
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from simple_history.models import HistoricalRecords

from billing.methods import PaymentMethod
from core.fields import MoneyField
from pricebook.models import PricedLine, Quote, Service


class RecurringSeries(models.Model):
    """Repeating Monthly or Quarterly Maintenance visits, booked by the owner."""

    class Frequency(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"

    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="series")
    vehicle = models.ForeignKey("vehicles.Vehicle", on_delete=models.PROTECT)
    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "recurring series"

    def __str__(self):
        return f"{self.get_frequency_display()} {self.service} for {self.customer}"


class Recorded(models.TextChoices):
    """How an arrival or departure was recorded (decision 0062). Automatic
    is for the companion app, a later add-on."""

    NOTIFICATION = "notification", "From the notification"
    JOB_SCREEN = "job_screen", "On the job screen"
    EDITED = "edited", "Edited"
    AUTOMATIC = "automatic", "Automatic"


class Appointment(models.Model):
    """One job: one vehicle at one address on one day, with its priced lines."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        BOOKED = "booked", "Booked"
        COMPLETED = "completed", "Completed"
        CANCELED = "canceled", "Canceled"

    class Source(models.TextChoices):
        WEBSITE = "website", "Website"
        OWNER = "owner", "Owner"
        IMPORT = "import", "Imported"

    class CanceledBy(models.TextChoices):
        CUSTOMER = "customer", "Customer canceled"
        BUSINESS = "business", "Dixie Detail canceled"

    class Confirmation(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        UNCONFIRMED = "unconfirmed", "Unconfirmed"

    class UnconfirmedReason(models.TextChoices):
        TEXT_REPLY = "text_reply", "Waiting for a text reply"
        CALL = "call", "Call to confirm"

    class ConfirmedHow(models.TextChoices):
        KNOWN_CUSTOMER = "known_customer", "Known customer"
        CONTROL_APP = "control_app", "Booked in the control app"
        TEXT_REPLY = "text_reply", "Text reply"
        MANAGER = "manager", "Marked by a manager"

    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="appointments"
    )
    vehicle = models.ForeignKey(
        "vehicles.Vehicle", on_delete=models.PROTECT, null=True, blank=True, related_name="appointments"
    )
    service_address = models.ForeignKey(
        "customers.Address", on_delete=models.PROTECT, null=True, blank=True, related_name="appointments"
    )
    # Stored in UTC, shown in Eastern (decision 0048).
    scheduled_start = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.BOOKED)
    source = models.CharField(max_length=10, choices=Source.choices)
    crew_size = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2")], default=1)
    # The times as booked, so a later settings or pricebook change never
    # alters them (decision 0056). Time on site is their sum. Empty on
    # imported jobs that did not record them.
    setup_minutes = models.PositiveIntegerField(null=True, blank=True)
    service_minutes = models.PositiveIntegerField(
        null=True, blank=True, help_text="Service time for the crew, rounded to 15 minutes."
    )
    breakdown_minutes = models.PositiveIntegerField(null=True, blank=True)
    # The quote a booking was made from (decision 0059). A quote books one appointment.
    quote = models.OneToOneField(
        Quote, on_delete=models.PROTECT, null=True, blank=True, related_name="appointment"
    )
    preferred_payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, blank=True)
    # The drive from the home base to the service address, with traffic
    # predicted for the start time, worked out at booking (geo.drive).
    # Estimated means it came from straight-line distance because Google
    # could not be asked. Empty when there was no address or home base.
    drive_minutes = models.PositiveIntegerField(null=True, blank=True)
    drive_estimated = models.BooleanField(default=False)
    series = models.ForeignKey(
        RecurringSeries, on_delete=models.PROTECT, null=True, blank=True, related_name="appointments"
    )
    # The link to its events on the Jobs calendar (decision 0098): the
    # events' IDs are made from it, and it is in their private extended
    # properties. jobs_calendar_event_id is the job event's ID once written.
    calendar_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    jobs_calendar_event_id = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    baserow_id = models.PositiveIntegerField(null=True, blank=True, unique=True)
    # The reference a website booking gives the customer, such as
    # "B7K4M9P2"; empty for jobs booked any other way.
    reference = models.CharField(max_length=12, unique=True, null=True, blank=True)
    # A test record (public-api.md): kept out of reports and the Jobs
    # calendar, and removed by delete_test_records.
    is_test = models.BooleanField("test record", default=False, db_default=False)
    # How quiet matching placed a website booking (customers.matching): the
    # name and vehicle as typed, whether it matched, and the address,
    # vehicle and consent records the booking added, so the review queue can
    # undo them. Empty for jobs booked any other way.
    intake = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    # When the balance was paid in full (billing.payments, decision 0144);
    # empty while anything is owed.
    paid_at = models.DateTimeField(null=True, blank=True)
    # Who canceled a canceled job, who pressed the button and when (decision
    # 0095). Empty on jobs canceled before these were recorded, and on
    # imported canceled jobs.
    canceled_by = models.CharField(max_length=10, choices=CanceledBy.choices, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    canceled_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Whether the customer has confirmed the job (decision 0112). A website
    # booking from a new customer starts unconfirmed, with the reason: a
    # text reply is awaited (text consent given) or someone calls. It still
    # holds its time. How and when it was confirmed are recorded; they are
    # empty on jobs from before confirmations were recorded, which are all
    # confirmed.
    confirmation = models.CharField(
        max_length=12, choices=Confirmation.choices, default=Confirmation.CONFIRMED, db_default=Confirmation.CONFIRMED
    )
    unconfirmed_reason = models.CharField(max_length=12, choices=UnconfirmedReason.choices, blank=True)
    confirmed_how = models.CharField(max_length=16, choices=ConfirmedHow.choices, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    confirmation_note = models.CharField(max_length=300, blank=True)
    # "Don't ask for a review" (decision 0136): set by a manager on the job's
    # screen; the job sends no review request, and turning it on stops one
    # already queued.
    no_review_request = models.BooleanField("Don't ask for a review", default=False, db_default=False)
    # Customer pricing (decision 0171): a manager turned the customer's
    # pricing rules off for this job, with the reason.
    no_customer_pricing = models.BooleanField("Don't use customer pricing for this job", default=False, db_default=False)
    no_customer_pricing_reason = models.CharField(max_length=300, blank=True)
    # A website booking re-quoted with the customer's rules: the quote the
    # website showed, kept for history.
    website_quote = models.ForeignKey("pricebook.Quote", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # A website booking whose customer has pricing rules, waiting for its
    # customer match to be settled before they can be applied.
    customer_pricing_pending = models.BooleanField(default=False, db_default=False)
    # The morning drive refresh (appointments.day_of, decision 0141): where
    # drive_minutes was last measured from ("home base", "start point" or
    # "previous job"; empty for the drive at booking), when, and a note when
    # it changed by more than the setting.
    drive_from = models.CharField(max_length=20, blank=True)
    drive_checked_at = models.DateTimeField(null=True, blank=True)
    drive_note = models.CharField(max_length=300, blank=True)
    # The total the owner typed after tax on Reprice (decision 0177). While
    # the price and its worked-out tax come to exactly a cent less,
    # billing.tax adds that cent to the local tax; at any other difference
    # the job has changed since, and this is ignored.
    typed_total = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Arrived and Departed, one tap each (decision 0062): when, how it was
    # recorded, and, from a tap on the job screen with location allowed, how
    # far the phone was from the job's address. Never the coordinates.
    arrived_at = models.DateTimeField(null=True, blank=True)
    arrived_how = models.CharField(max_length=12, choices=Recorded.choices, blank=True)
    arrived_distance_meters = models.PositiveIntegerField(null=True, blank=True)
    departed_at = models.DateTimeField(null=True, blank=True)
    departed_how = models.CharField(max_length=12, choices=Recorded.choices, blank=True)
    departed_distance_meters = models.PositiveIntegerField(null=True, blank=True)

    # The reason is text: the log says what changed on a job, its price and
    # its time as well as why (decision 0188).
    history = HistoricalRecords(history_change_reason_field=models.TextField(null=True))

    class Meta:
        ordering = ["-scheduled_start"]
        indexes = [models.Index(fields=["scheduled_start"])]

    def __str__(self):
        return f"{self.customer} on {self.scheduled_start:%Y-%m-%d}"

    @property
    def is_unconfirmed(self):
        """A booked job the customer hasn't confirmed yet. A completed or
        canceled job is never shown as unconfirmed."""
        return self.status == self.Status.BOOKED and self.confirmation == self.Confirmation.UNCONFIRMED

    @property
    def total_before_tax(self):
        return sum((line.amount for line in self.lines.all()), Decimal("0.00"))

    @property
    def is_no_charge(self):
        return self.lines.filter(kind=AppointmentLine.Kind.NO_CHARGE).exists()

    @property
    def time_on_site_minutes(self):
        """Setup + service time + breakdown, or None when any is missing."""
        parts = (self.setup_minutes, self.service_minutes, self.breakdown_minutes)
        return None if None in parts else sum(parts)

    @property
    def minutes_on_site(self):
        """The actual time on site, from Arrived to Departed, or None."""
        if self.arrived_at is None or self.departed_at is None or self.departed_at < self.arrived_at:
            return None
        return round((self.departed_at - self.arrived_at).total_seconds() / 60)

    @property
    def ends_at(self):
        """When the crew leaves: the start plus the time on site, or None.
        Added in UTC, so a job across the change to or from daylight saving
        time lasts exactly its minutes."""
        minutes = self.time_on_site_minutes
        if minutes is None:
            return None
        return self.scheduled_start.astimezone(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)

    @property
    def cancel_notice(self):
        """How long before the start the job was canceled, or None when not
        recorded. Negative when canceled after the start time."""
        if self.canceled_at is None:
            return None
        return self.scheduled_start - self.canceled_at

    @classmethod
    @transaction.atomic
    def book_from_quote(cls, quote, **fields):
        """Book an appointment from a quote: the quote's lines become its line
        snapshot exactly, and its crew and times are copied as booked. The
        price is never taken from anywhere else (decision 0059).

        fields are the appointment's own details, such as customer,
        scheduled_start and source.
        """
        if Appointment.objects.filter(quote=quote).exists():
            raise ValueError(f"Quote {quote.pk} is already booked.")
        appointment = cls.objects.create(
            quote=quote,
            crew_size=quote.crew_size,
            setup_minutes=quote.setup_minutes,
            service_minutes=quote.service_minutes,
            breakdown_minutes=quote.breakdown_minutes,
            **fields,
        )
        for quote_line in quote.lines.all():
            AppointmentLine.objects.create(
                appointment=appointment,
                **{name: getattr(quote_line, name) for name in PricedLine.COPIED_FIELDS},
            )
        return appointment


class AppointmentLine(PricedLine):
    """One priced line on an appointment, copied when it is booked.

    This is the line snapshot (decision 0033): every value is copied from the
    quote it was booked from (decision 0059), or from the pricebook, so a later
    pricebook change cannot alter a booked or completed job. The links to the
    service, promotion, version, vehicle class and size variant are for
    reporting; the copied fields are what was charged.
    """

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="lines")
    reason = models.TextField(blank=True)
    # Paid for by a Full service gift card: the card's amount is its price
    # (billing.covers, decision 0199).
    covered = models.BooleanField(default=False, db_default=False)

    history = HistoricalRecords()

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(kind__in=["adjustment", "no_charge"]) | ~Q(reason=""),
                name="line_adjustment_has_reason",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["service", "add_on", "condition", "custom"], amount__gte=0)
                | Q(kind__in=["promotion", "no_charge", "customer_price"], amount__lte=0)
                | Q(kind="adjustment"),
                name="line_amount_sign_matches_kind",
            ),
        ]

    @classmethod
    def snapshot(cls, appointment, price, **fields):
        """A new, unsaved line copied from a price in a published version."""
        if not price.version.is_published:
            raise ValueError("Appointments are priced from a published pricebook version.")
        service = price.service
        kind = cls.Kind.ADD_ON if service.kind == Service.Kind.ADD_ON else cls.Kind.SERVICE
        return cls(
            appointment=appointment,
            kind=kind,
            description=service.name,
            amount=price.price,
            one_person_service_hours=price.one_person_service_hours,
            vehicle_class_name=price.vehicle_class.name,
            size_variant_value=price.size_variant.value if price.size_variant else None,
            size_variant_label=price.size_variant.label if price.size_variant else "",
            vehicle_class=price.vehicle_class,
            size_variant=price.size_variant,
            service=service,
            pricebook_version=price.version,
            **fields,
        )


    @classmethod
    def for_promotion(cls, appointment, promotion, amount, **fields):
        """A new, unsaved promotion line taking the promotion's discount off
        amount. A voucher applies this way too (decision 0054)."""
        return cls(
            appointment=appointment,
            kind=cls.Kind.PROMOTION,
            description=promotion.name,
            amount=-promotion.discount_on(amount),
            promotion=promotion,
            **fields,
        )


class MatchFlag(models.Model):
    """A difference between a booking and the customer record it was quietly
    matched to, waiting for the owner (returning-customers.md, decision 0034).

    A vehicle flag about identical vehicles (decision 0067) lists the
    customer's vehicles with the booking's make, model and year in
    record_choices, for the owner to say which one it was.
    """

    class Field(models.TextChoices):
        NAME = "name", "Name"
        ADDRESS = "address", "Address"
        VEHICLE = "vehicle", "Vehicle"

    class Resolution(models.TextChoices):
        UPDATE_RECORD = "update_record", "Update the record"
        KEEP_RECORD = "keep_record", "Keep the record"
        ADD_ALONGSIDE = "add_alongside", "Add alongside"
        MOVE_TO_NEW_CUSTOMER = "move_to_new_customer", "Move the booking to a new customer"

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="match_flags")
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="match_flags")
    field = models.CharField(max_length=10, choices=Field.choices)
    booked_value = models.TextField()
    record_value = models.TextField(blank=True)
    # The address or vehicle the booking added to the record, which the job uses.
    booked_address = models.ForeignKey("customers.Address", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    booked_vehicle = models.ForeignKey("vehicles.Vehicle", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # The record's versions, as ids of the customer's addresses or vehicles.
    record_choices = models.JSONField(default=list, blank=True)
    identical_vehicles = models.BooleanField(default=False)
    resolution = models.CharField(max_length=30, choices=Resolution.choices, blank=True)
    # What the choice did, in plain words, such as "Picked 2019 Toyota RAV4, white".
    resolution_note = models.CharField(max_length=300, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.get_field_display()} differs on {self.appointment}"

    @property
    def is_open(self):
        return not self.resolution


class RepricingDecision(models.Model):
    """The owner's choice for one booked job when a pricebook version is
    published (pricebook-changes.md): the price, and for a job whose service
    time the version changes, the time (decision 0161). Every choice is logged."""

    class Choice(models.TextChoices):
        KEEP = "keep", "Keep booked price"
        USE_NEW = "use_new", "Use new price"
        CUSTOM = "custom", "Custom amount"

    class TimeChoice(models.TextChoices):
        NEW = "new", "Take new time"
        KEEP = "keep", "Keep booked time"

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="repricing_decisions")
    pricebook_version = models.ForeignKey("pricebook.PricebookVersion", on_delete=models.PROTECT)
    choice = models.CharField(max_length=10, choices=Choice.choices)
    old_amount = MoneyField()
    new_amount = MoneyField()
    # Blank, with no times, when the version doesn't change the job's time.
    time_choice = models.CharField(max_length=4, choices=TimeChoice.choices, blank=True)
    old_time_on_site_minutes = models.PositiveIntegerField(null=True, blank=True)
    new_time_on_site_minutes = models.PositiveIntegerField(null=True, blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    def __str__(self):
        return f"{self.get_choice_display()} for {self.appointment}"



class VisitTimeEdit(models.Model):
    """A change by hand to a job's Arrived or Departed time (decision 0062):
    what it was, what it became, who and when."""

    class Which(models.TextChoices):
        ARRIVED = "arrived", "Arrived"
        DEPARTED = "departed", "Departed"

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="visit_time_edits")
    which = models.CharField(max_length=10, choices=Which.choices)
    before = models.DateTimeField(null=True, blank=True)
    before_how = models.CharField(max_length=12, choices=Recorded.choices, blank=True)
    after = models.DateTimeField(null=True, blank=True)
    edited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    edited_at = models.DateTimeField()

    class Meta:
        ordering = ["-edited_at", "-pk"]


class DayOfState(models.Model):
    """One row: the day the morning drive refresh last ran (day_of)."""

    drives_refreshed_on = models.DateField(null=True, blank=True)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]
