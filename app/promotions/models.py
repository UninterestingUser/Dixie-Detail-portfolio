"""Named promotions, such as a seasonal sale, and free vouchers (decision
0054). When a promotion applies is in promotions.offers (decision 0189)."""

from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.db.models import Q
from simple_history.models import HistoricalRecords

from core.fields import MoneyField


class Promotion(models.Model):
    class Kind(models.TextChoices):
        PERCENT_OFF = "percent_off", "Percentage off"
        AMOUNT_OFF = "amount_off", "Dollar amount off"
        FIXED_PRICE = "fixed_price", "Fixed price"
        VOUCHER = "voucher", "Free voucher"

    class AppliesTo(models.TextChoices):
        BOOKINGS = "bookings", "New bookings"
        GIFT_CARDS = "gift_cards", "Gift cards"
        BOTH = "both", "Both"

    name = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # A percentage for percent_off; dollars for amount_off, fixed_price and voucher.
    value = models.DecimalField(max_digits=10, decimal_places=2)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    promo_code = models.CharField(max_length=40, unique=True, null=True, blank=True)
    banner_text = models.CharField(max_length=200, blank=True)
    on_website = models.BooleanField(
        default=False, help_text="Decides nothing: an active promotion applies everywhere (decision 0189)."
    )
    # New bookings, Full service gift card sales, or both (decision 0199).
    applies_to = models.CharField(max_length=10, choices=AppliesTo.choices, default=AppliesTo.BOOKINGS, db_default=AppliesTo.BOOKINGS)
    services = models.ManyToManyField(
        "pricebook.Service", blank=True, help_text="A promotion with none never applies by itself."
    )
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    history = HistoricalRecords(m2m_fields=[services])

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(value__gte=0), name="promotion_value_not_negative"),
            models.CheckConstraint(
                condition=~Q(kind="percent_off") | Q(value__lte=100),
                name="promotion_percent_at_most_100",
            ),
            models.CheckConstraint(
                condition=Q(starts_on__isnull=True) | Q(ends_on__isnull=True) | Q(ends_on__gte=models.F("starts_on")),
                name="promotion_ends_after_start",
            ),
            models.CheckConstraint(
                condition=~Q(kind="voucher") | Q(promo_code__isnull=False),
                name="voucher_has_code",
            ),
        ]

    # The kinds that apply by themselves (decision 0189).
    SALES = (Kind.PERCENT_OFF, Kind.AMOUNT_OFF)
    # The services of a copy as it once stood (promotions.offers.as_it_was).
    services_then = None

    def __str__(self):
        return self.name

    @property
    def service_ids(self):
        return self.services_then if self.services_then is not None else {service.pk for service in self.services.all()}

    def covers(self, service_ids):
        """Whether it comes off any of the services; one with none listed,
        such as an imported one, comes off every service."""
        own = self.service_ids
        return not own or bool(own & set(service_ids))

    @property
    def applies_by_itself(self):
        """Whether it is a sale the owner set up in full. The ones imported
        with past jobs never are, nor one that asks for a code."""
        return bool(self.active and not self.promo_code and self.kind in self.SALES and self.starts_on and self.ends_on and self.service_ids)

    def runs_on(self, day):
        """Whether the day is one of its days, the first and last included."""
        return not (self.starts_on and day < self.starts_on) and not (self.ends_on and day > self.ends_on)

    @property
    def is_used(self):
        """Whether a job, a quote or a gift card sale has it, so it can be
        ended, not deleted."""
        from appointments.models import AppointmentLine
        from billing.models import GiftCard, GiftCardSale
        from pricebook.models import Quote, QuoteLine

        return (AppointmentLine.objects.filter(promotion=self).exists() or QuoteLine.objects.filter(promotion=self).exists()
                or Quote.objects.filter(promotions=self).exists() or GiftCard.objects.filter(promotions=self).exists()
                or GiftCardSale.objects.filter(promotions=self).exists())

    def discount_on(self, amount):
        """How much this promotion takes off an amount before tax, never more
        than the amount itself."""
        if self.kind in (self.Kind.AMOUNT_OFF, self.Kind.VOUCHER):
            return min(self.value, amount)
        if self.kind == self.Kind.FIXED_PRICE:
            return max(amount - self.value, Decimal("0.00"))
        # Rounded to the nearest cent, an exact half cent up (decision 0055).
        return (amount * self.value / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
