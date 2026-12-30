"""Sales tax rates, gift cards (decision 0146), payments and refunds, and the
Stripe records behind card payments (decision 0144): each Stripe charge,
each webhook event handled, each job's pay link and a job waiting for a Tap
to Pay payment. The rules are in billing.payments."""

from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from simple_history.models import HistoricalRecords

from billing.methods import PaymentMethod
from core.fields import MoneyField, PercentField, PhoneField


class TaxJurisdiction(models.Model):
    """A state, county or city whose sales tax rate applies to an address.

    Tennessee's come from the Department of Revenue's rate boundaries
    (import_tax_rates): a city, or a county's unincorporated area, with the
    state's situs code. A state outside Tennessee, such as Georgia, is one
    jurisdiction of kind state with the per-state rate (decision 0037).
    """

    class Kind(models.TextChoices):
        STATE = "state", "State"
        COUNTY = "county", "County"
        CITY = "city", "City"

    state = models.CharField(max_length=2)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # The Department of Revenue's situs code, such as 0601 for Cleveland, or
    # the state's two letters for a per-state rate. Empty for older rows.
    code = models.CharField(max_length=10, unique=True, null=True, blank=True)
    # The county a Tennessee city or unincorporated area is in, such as "Bradley".
    county = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["state", "name"]
        constraints = [
            models.UniqueConstraint(fields=["state", "name", "kind"], name="unique_tax_jurisdiction")
        ]

    def __str__(self):
        return f"{self.name}, {self.state}"


class TaxRate(models.Model):
    """A jurisdiction's rates from a date (sales-tax.md). A job is taxed at the
    approved rate in effect on the day of service.

    A rate the scheduled check finds changed is stored without approved_at:
    it waits for the owner, who approves it with its effective date or
    rejects it, and is never used until approved.
    """

    jurisdiction = models.ForeignKey(TaxJurisdiction, on_delete=models.PROTECT, related_name="rates")
    state_rate = PercentField()
    local_rate = PercentField()
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    found_at = models.DateTimeField(default=timezone.now, help_text="When the rate was read from the state's data.")

    history = HistoricalRecords()

    class Meta:
        ordering = ["jurisdiction", "-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["jurisdiction", "effective_from"], name="one_rate_per_start_date")
        ]

    def __str__(self):
        return f"{self.jurisdiction}: {self.state_rate}% + {self.local_rate}% from {self.effective_from}"

    @property
    def combined_rate(self):
        return self.state_rate + self.local_rate

    @property
    def is_pending(self):
        return self.approved_at is None and self.rejected_at is None


class TaxBoundary(models.Model):
    """The area of one Tennessee jurisdiction, from the Department of
    Revenue's rate boundaries, as a GeoJSON Polygon or MultiPolygon in
    longitude and latitude. A city is cut out of its county's unincorporated
    area, so a point is in at most one boundary. The bounding box finds the
    candidates for a point before the polygon test."""

    jurisdiction = models.OneToOneField(TaxJurisdiction, on_delete=models.CASCADE, related_name="boundary")
    geometry = models.JSONField()
    # A hash of the geometry, so an import can tell whether it changed.
    geometry_hash = models.CharField(max_length=64)
    min_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    max_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    min_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    max_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    imported_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name_plural = "tax boundaries"

    def __str__(self):
        return f"Boundary of {self.jurisdiction}"


class GiftCardBalanceError(Exception):
    """Raised when a payment would take a gift card below zero."""


class SoldWork(models.Model):
    """What a gift card is sold for (decision 0199), the same on an unpaid
    sale and on its card. A Cash value card is dollars alone. A Full service
    card is also for one service in one class and size, with a condition and
    add-ons, and keeps how its price was made up: the lines, their total
    before tax, and the tax at the highest rate on file that day."""

    class Kind(models.TextChoices):
        CASH_VALUE = "cash_value", "Cash value"
        FULL_SERVICE = "full_service", "Full service"

    class Channel(models.TextChoices):
        PHONE = "phone", "Phone"
        TEXT = "text", "Text"
        EMAIL = "email", "Email"
        IN_PERSON = "in_person", "In person"
        OTHER = "other", "Other"

    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.CASH_VALUE, db_default=Kind.CASH_VALUE)
    service = models.ForeignKey("pricebook.Service", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    vehicle_class = models.ForeignKey("vehicles.VehicleClass", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    size_variant = models.ForeignKey("vehicles.SizeVariant", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    condition_level = models.PositiveSmallIntegerField(null=True, blank=True)
    add_ons = models.ManyToManyField("pricebook.Service", blank=True, related_name="+")
    # The vehicle in words, when it was given by year, make and model.
    vehicle_words = models.CharField(max_length=200, blank=True, db_default="")
    # [{"kind", "description", "amount"}], amounts as text.
    price_lines = models.JSONField(default=list, blank=True, db_default=[])
    before_tax = MoneyField(null=True, blank=True)
    sales_tax = MoneyField(null=True, blank=True)
    tax_rate = PercentField(null=True, blank=True)
    promotions = models.ManyToManyField("promotions.Promotion", blank=True, related_name="+")

    # A buyer with no customer record, as typed: any of it can be missing
    # (decision 0200). Empty when buyer is set.
    buyer_first_name = models.CharField(max_length=100, blank=True, db_default="")
    buyer_last_name = models.CharField(max_length=100, blank=True, db_default="")
    buyer_phone = PhoneField(blank=True, default="", db_default="")
    # Where the conversation and the sale happened (decision 0200). Empty when
    # nobody said; channel_other is the words for Other.
    channel = models.CharField(max_length=12, choices=Channel.choices, blank=True, db_default="")
    channel_other = models.CharField(max_length=100, blank=True, db_default="")

    # The fields copied from a sale onto its card; the two lists of links are set after.
    WORK_FIELDS = ("kind", "service", "vehicle_class", "size_variant", "condition_level", "vehicle_words", "price_lines",
                   "before_tax", "sales_tax", "tax_rate", "buyer_first_name", "buyer_last_name", "buyer_phone",
                   "channel", "channel_other")

    class Meta:
        abstract = True

    @property
    def bought_by(self):
        """The buyer in words: the customer, or the name typed, or empty."""
        return str(self.buyer) if self.buyer else f"{self.buyer_first_name} {self.buyer_last_name}".strip()

    @property
    def sold_by_way_of(self):
        """The channel in words, such as "Email" or the words typed for Other, or empty."""
        return self.channel_other or self.get_channel_display()

    @property
    def given_by(self):
        """The buyer's first name, for the card and a notification, or empty."""
        return self.buyer.first_name if self.buyer else self.buyer_first_name

    @property
    def is_full_service(self):
        return self.kind == self.Kind.FULL_SERVICE

    @property
    def vehicle_type(self):
        """"Large, three rows"."""
        if self.vehicle_class is None:
            return ""
        return f"{self.vehicle_class}, {self.size_variant.label}" if self.size_variant else str(self.vehicle_class)

    @property
    def shown_lines(self):
        """[(description, amount)] of how the price was made up."""
        return [(line["description"], Decimal(line["amount"])) for line in self.price_lines]


class GiftCard(SoldWork):
    """A gift card sold as a dollar balance, sales tax included (decision 0054).

    The balance is money owed until it is used, and can be spent across several
    jobs; a Full service card, still whole, can pay for the work it was sold
    for instead (GiftCardCover). Each use is a gift-card payment on a job; the balance is the amount
    sold less those payments, plus any refund of one, which goes back onto the
    card, and never goes below zero. The rules are in billing.gift_cards
    (decision 0146).
    """

    code = models.CharField(max_length=40, unique=True)
    amount = MoneyField(help_text="The balance when sold, sales tax included.")
    buyer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_cards_bought"
    )
    # A recipient who is not yet a customer is named here until they book.
    recipient = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_cards_received",
    )
    recipient_name = models.CharField(max_length=150, blank=True)
    # The sale, for the Phase 6 export: the day, the method (the account the
    # buyer paid into) and its reference, and for a Tap to Pay sale Stripe's
    # fee and net (its StripeCharge points here). No sales tax is charged.
    sold_at = models.DateTimeField()
    sale_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    sale_reference = models.CharField(max_length=200, blank=True)
    # What the buyer paid over the card's amount (decision 0201): income, and
    # never on the card or in what it owes.
    sale_tip = MoneyField(default=0, db_default=0)
    processor_fee = MoneyField(null=True, blank=True)
    net_amount = MoneyField(null=True, blank=True)
    sold_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    notes = models.TextField(blank=True)
    export_batch = models.ForeignKey(
        "bookkeeping.ExportBatch", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_cards"
    )
    # A void, by a manager with a reason: the balance it released, and how
    # that went back to the buyer, if it did (empty when it didn't). How a
    # void posts in GnuCash is settled in Phase 6 (decision 0146); its own
    # export batch keeps it apart from the sale's.
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    void_reason = models.TextField(blank=True)
    void_balance = MoneyField(null=True, blank=True, help_text="The balance the void released.")
    void_given_back_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, blank=True,
        help_text="How the released balance went back to the buyer; empty when it didn't.",
    )
    void_given_back_reference = models.CharField(max_length=200, blank=True)
    void_export_batch = models.ForeignKey(
        "bookkeeping.ExportBatch", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_card_voids"
    )

    history = HistoricalRecords()

    class Meta:
        ordering = ["-sold_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="gift_card_amount_positive"),
            models.CheckConstraint(condition=Q(sale_tip__gte=0), name="gift_card_sale_tip_not_negative"),
            models.CheckConstraint(
                condition=Q(voided_at__isnull=True) | (~Q(void_reason="") & Q(void_balance__isnull=False)),
                name="gift_card_void_has_reason",
            ),
            models.CheckConstraint(condition=~Q(sale_method="gift_card"), name="gift_card_not_sold_by_gift_card"),
            models.CheckConstraint(
                condition=~Q(kind="full_service") | Q(service__isnull=False, vehicle_class__isnull=False),
                name="gift_card_full_service_has_service",
            ),
        ]

    def __str__(self):
        return f"Gift card {self.code}"

    def used(self, excluding=None):
        """What its payments took, less what refunds of them put back."""
        payments = self.payments.all()
        if excluding is not None:
            payments = payments.exclude(pk=excluding)
        spent = payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        returned = Refund.objects.filter(payment__in=payments).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        return spent - returned

    @property
    def balance(self):
        """What is left to spend: nothing once voided."""
        if self.voided_at is not None:
            return Decimal("0.00")
        return self.amount - self.used()

    @property
    def sale_received(self):
        """Everything the buyer paid: the card and the tip."""
        return self.amount + self.sale_tip

    @property
    def is_voided(self):
        return self.voided_at is not None


class GiftCardSale(SoldWork):
    """A gift card being sold (decision 0199). It is a record of its own, not
    a gift card: the card and its code are made when the sale is paid, so
    nothing that reads gift cards can count one nobody paid for. The price is
    the one it was made at. A paid sale stays for its pay link's page."""

    amount = MoneyField(help_text="What the buyer pays, sales tax included.")
    buyer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_card_sales")
    recipient_name = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Empty while the sale is unpaid.
    gift_card = models.OneToOneField(GiftCard, on_delete=models.CASCADE, null=True, blank=True, related_name="sale")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="gift_card_sale_amount_positive"),
            models.CheckConstraint(
                condition=~Q(kind="full_service") | Q(service__isnull=False, vehicle_class__isnull=False),
                name="gift_card_sale_full_service_has_service",
            ),
        ]

    def __str__(self):
        return f"Gift card sale {self.pk}"

    @property
    def is_paid(self):
        return self.gift_card_id is not None


class Payment(models.Model):
    """Money, or goods in a trade, received for an appointment.

    A job paid two ways has two payments. A gift card or prepayment is a
    payment recorded before the job. The tip may be negative: a customer who
    paid less than the total is recorded with a negative tip. A gift-card
    payment uses a card's balance, and a refund of one goes back onto the
    card; the one imported gift-card job has no card and stays a plain
    prepayment (decision 0054).
    """

    appointment = models.ForeignKey(
        "appointments.Appointment", on_delete=models.PROTECT, related_name="payments"
    )
    method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    # An imported payment split between two methods, whose split amounts were
    # never recorded (data-migration.md). Empty for every other payment.
    split_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, blank=True, help_text="Second method of a split payment."
    )
    # Toward the job, excluding the tip. For a trade, the value of the goods.
    amount = MoneyField()
    tip = MoneyField(default=0)
    paid_at = models.DateTimeField()
    reference = models.CharField(
        max_length=200, blank=True, help_text="Processor reference, check number or gift card number."
    )
    goods_description = models.TextField(blank=True, help_text="For a trade: what was received.")
    gift_card = models.ForeignKey(
        GiftCard, on_delete=models.PROTECT, null=True, blank=True, related_name="payments"
    )
    # Stripe's fee and what reached the Stripe balance, for every Stripe
    # payment (the Phase 6 export). Empty for every other payment.
    processor_fee = MoneyField(null=True, blank=True)
    net_amount = MoneyField(null=True, blank=True)
    # The Stripe charge (ch_...) a card or Cash App Pay payment came from.
    stripe_charge_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    export_batch = models.ForeignKey(
        "bookkeeping.ExportBatch", on_delete=models.PROTECT, null=True, blank=True, related_name="payments"
    )
    # Where an imported payment came from, such as "bookkeeping:123", so a
    # re-run of the import updates it (decision 0051). Empty otherwise.
    import_key = models.CharField(max_length=60, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["paid_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name="payment_amount_not_negative"),
            models.CheckConstraint(
                condition=~Q(method="trade") | ~Q(goods_description=""),
                name="trade_records_goods",
            ),
            models.CheckConstraint(
                condition=Q(gift_card__isnull=True) | Q(method="gift_card"),
                name="gift_card_payment_method",
            ),
        ]

    def __str__(self):
        return f"{self.get_method_display()} {self.amount} for {self.appointment}"

    def save(self, *args, **kwargs):
        if self.gift_card_id is None:
            return super().save(*args, **kwargs)
        with transaction.atomic():
            # Lock the card so two payments cannot both spend the same balance.
            card = GiftCard.objects.select_for_update().get(pk=self.gift_card_id)
            if self._state.adding and card.is_voided:
                raise GiftCardBalanceError(f"Gift card {card.code} is voided.")
            if self.amount > card.amount - card.used(excluding=self.pk):
                raise GiftCardBalanceError(f"Gift card {card.code} does not have {self.amount} left.")
            super().save(*args, **kwargs)


    @property
    def received(self):
        """Everything received: toward the job and the tip."""
        return self.amount + self.tip

    @property
    def refunded(self):
        return self.refunds.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    @property
    def is_stripe(self):
        return bool(self.stripe_charge_id)


class GiftCardCover(models.Model):
    """A Full service card paying for the work it was sold for (decision
    0199, billing.covers). The job's covered lines (AppointmentLine.covered)
    then come to before_tax, and before_tax and sales_tax to exactly the
    card's amount. What the lines were is kept, to put back when the payment
    is taken off or refunded in full: released_at is set then, and the
    payment, if it stays with its refund, no longer counts toward the job."""

    payment = models.OneToOneField(Payment, on_delete=models.CASCADE, related_name="cover")
    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="gift_card_covers")
    gift_card = models.ForeignKey(GiftCard, on_delete=models.PROTECT, related_name="covers")
    before_tax = MoneyField()
    sales_tax = MoneyField()
    # The job's priced lines as they are without the card, and what came off
    # its on-site adjustments (billing.covers).
    lines_before = models.JSONField()
    adjustments_before = models.JSONField(default=list)
    typed_total_before = MoneyField(null=True, blank=True)
    # "Cover it anyway": a manager's reason when the job isn't what the card was sold for.
    override_reason = models.CharField(max_length=300, blank=True)
    made_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    made_at = models.DateTimeField(default=timezone.now)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["made_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["appointment"], condition=Q(released_at__isnull=True), name="one_gift_card_cover_per_job"),
            models.UniqueConstraint(fields=["gift_card"], condition=Q(released_at__isnull=True), name="gift_card_covers_one_job"),
        ]

    def __str__(self):
        return f"Gift card {self.gift_card_id} on job {self.appointment_id}"


class SplitChange(models.Model):
    """A payment's split worked out again after its job's total changed
    (billing.payments.resplit, decision 0170): the split before and after,
    and what caused it, shown on the payment screen."""

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="split_changes")
    old_amount = MoneyField()
    old_tip = MoneyField()
    new_amount = MoneyField()
    new_tip = MoneyField()
    cause = models.CharField(max_length=300)
    changed_at = models.DateTimeField(default=timezone.now)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["changed_at", "id"]

    def __str__(self):
        return f"{self.payment}: {self.old_amount} + {self.old_tip} tip to {self.new_amount} + {self.new_tip} tip"


class ReceiptEmail(models.Model):
    """A receipt emailed from the control app (decision 0203): who it went
    to, when and who sent it, for the job's log. Only one Gmail took is
    kept, and never its text, which Gmail's Sent folder has. key is the
    screen's own, so a second tap on Send can't send it twice."""

    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="receipt_emails")
    key = models.UUIDField(unique=True, editable=False)
    to = models.EmailField()
    sent_at = models.DateTimeField(default=timezone.now)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    gmail_id = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["-sent_at", "-id"]

    def __str__(self):
        return f"Receipt emailed for job {self.appointment_id}"


class Refund(models.Model):
    """Money given back on a payment. A card refund is made in Stripe and
    arrives by webhook; any other is recorded by a manager with a reason.
    tax_refunded is the sales tax in it, by the job's share of tax
    (billing.payments.tax_in)."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = MoneyField()
    tax_refunded = MoneyField(default=0)
    reason = models.TextField()
    refunded_at = models.DateTimeField()
    # Stripe's refund (re_...), for one made in Stripe. Empty otherwise.
    stripe_refund_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    export_batch = models.ForeignKey(
        "bookkeeping.ExportBatch", on_delete=models.PROTECT, null=True, blank=True, related_name="refunds"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="refund_amount_positive"),
            models.CheckConstraint(condition=~Q(reason=""), name="refund_has_reason"),
        ]

    def __str__(self):
        return f"Refund {self.amount} on {self.payment}"


class PaymentSettings(models.Model):
    """One row: the payment settings a manager changes on Account, Payments,
    with change history (decision 0144)."""

    unpaid_days = models.PositiveSmallIntegerField(
        "Days before an unpaid job is an alert", default=3,
        help_text="A completed job with a balance this many days after it was completed goes on Alerts.",
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "payment settings"

    def __str__(self):
        return "Payment settings"

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


# A pay link, or a wait for Tap to Pay, is for a job or a gift card sale.
ONE_THING_TO_PAY = Q(appointment__isnull=False, gift_card_sale__isnull=True) | Q(appointment__isnull=True, gift_card_sale__isnull=False)


class PayLink(models.Model):
    """The short payment link of a job or of a gift card sale, exactly one
    (decision 0199), https://api.dixiedetail.com/pay/<code> (decision 0144),
    and with the same code its receipt, /receipt/<code> (decision 0190). The
    code is random and unguessable, one for each, and never expires: opening
    it makes a Stripe Checkout session for what is owed then, and reuses one
    made shortly before for the same amount."""

    appointment = models.OneToOneField("appointments.Appointment", on_delete=models.CASCADE, related_name="pay_link", null=True, blank=True)
    gift_card_sale = models.OneToOneField(GiftCardSale, on_delete=models.CASCADE, related_name="pay_link", null=True, blank=True)
    code = models.CharField(max_length=8, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # The last Checkout session made for it.
    session_id = models.CharField(max_length=100, blank=True)
    session_url = models.TextField(blank=True)
    session_amount = MoneyField(null=True, blank=True)
    session_expires_at = models.DateTimeField(null=True, blank=True)
    # When the customer last came back from Checkout with a balance still
    # showing: a Stripe event should follow (payments.stripe_problem).
    returned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=ONE_THING_TO_PAY, name="pay_link_for_a_job_or_a_sale")]

    def __str__(self):
        return f"Pay link {self.code}"


class StripeEvent(models.Model):
    """A Stripe webhook event already handled, by its ID, so one Stripe
    sends again is answered without doing it twice."""

    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60)
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.event_id


class StripeCharge(models.Model):
    """One successful Stripe charge. One from a job's pay link is recorded
    on its job at once; a card-present one (Tap to Pay in Stripe's app)
    waits unmatched until someone confirms which job it was for, or says it
    wasn't for one (decision 0145)."""

    class Kind(models.TextChoices):
        LINK = "link", "Pay link"
        CARD_PRESENT = "card_present", "Tap to Pay"
        OTHER = "other", "Other Stripe payment"

    charge_id = models.CharField(max_length=100, unique=True)
    payment_intent_id = models.CharField(max_length=100, blank=True)
    checkout_session_id = models.CharField(max_length=100, blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # The whole charge, tip included; Stripe's fee and the net, once known.
    amount = MoneyField()
    fee = MoneyField(null=True, blank=True)
    net = MoneyField(null=True, blank=True)
    balance_transaction_id = models.CharField(max_length=100, blank=True)
    # The method saved: card, or Cash App Pay; and the wallet, such as Apple Pay.
    method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    wallet = models.CharField(max_length=30, blank=True)
    # The card's brand and last four digits, to tell two charges apart.
    card_label = models.CharField(max_length=40, blank=True)
    paid_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    # Received while PAYMENTS_LIVE was off: listed, never on Alerts,
    # never pushed, never matched or suggested to an imported job.
    before_launch = models.BooleanField(default=False)
    payment = models.OneToOneField(Payment, on_delete=models.SET_NULL, null=True, blank=True, related_name="stripe_charge")
    # Or the gift card it paid for: a Tap to Pay sale (decision 0146).
    gift_card = models.OneToOneField(GiftCard, on_delete=models.SET_NULL, null=True, blank=True, related_name="stripe_charge")
    # Refunds that came before the charge was matched, applied when it is.
    pending_refunds = models.JSONField(default=list, blank=True)
    # "Not for a job here", such as a job still booked through Setmore.
    dismissed_at = models.DateTimeField(null=True, blank=True)
    dismissed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    dismissed_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-paid_at"]

    def __str__(self):
        return f"Stripe charge {self.amount} at {self.paid_at:%Y-%m-%d %H:%M}"

    @property
    def is_open(self):
        return self.payment_id is None and self.gift_card_id is None and self.dismissed_at is None


class CardWait(models.Model):
    """A job waiting for a Tap to Pay payment: chosen "Card by Tap to Pay",
    it is offered the next card-present payment of at least its balance
    within 2 hours (decision 0145). Or a gift card sale waiting for one of
    at least its amount (decision 0201). Nothing is matched until someone
    confirms."""

    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="card_waits", null=True, blank=True)
    gift_card_sale = models.ForeignKey(GiftCardSale, on_delete=models.CASCADE, related_name="card_waits", null=True, blank=True)
    started_at = models.DateTimeField()
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # The balance when it started; a payment of at least this is offered.
    balance = MoneyField()
    ends_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    # Charges someone said weren't for this job.
    passed = models.ManyToManyField(StripeCharge, blank=True, related_name="+")

    class Meta:
        ordering = ["-started_at"]
        constraints = [models.CheckConstraint(condition=ONE_THING_TO_PAY, name="card_wait_for_a_job_or_a_sale")]

    def __str__(self):
        return f"Waiting for Tap to Pay on {self.appointment or self.gift_card_sale}"
