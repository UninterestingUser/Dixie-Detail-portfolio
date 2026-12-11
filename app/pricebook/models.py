"""The pricebook: services, numbered versions holding prices and rules, and
the quotes priced from them.

Prices are loaded from data/price-matrix.csv and the rules from
data/pricing-rules.yaml by the load_pricebook command; no price is written in
code. A version is edited as a draft and, once published, never changes
(decision 0033). A change is a new draft that becomes the next version. The
prices themselves are worked out by pricebook.pricing.
"""

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone
from simple_history.models import HistoricalRecords

from core.fields import HoursField, MoneyField, PercentField
from vehicles.models import check_size_variant_class


class PublishedVersionError(Exception):
    """Raised on an attempt to change a published pricebook version."""


class PricebookVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    number = models.PositiveIntegerField(unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    effective_date = models.DateField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status="draft") | Q(effective_date__isnull=False, published_at__isnull=False),
                name="published_version_has_dates",
            )
        ]

    def __str__(self):
        return f"Pricebook version {self.number} ({self.get_status_display()})"

    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED

    def save(self, *args, **kwargs):
        if self.pk and PricebookVersion.objects.filter(pk=self.pk, status=self.Status.PUBLISHED).exists():
            raise PublishedVersionError(f"Version {self.number} is published and cannot change.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.is_published:
            raise PublishedVersionError(f"Version {self.number} is published and cannot be deleted.")
        return super().delete(*args, **kwargs)

    def publish(self, effective_date):
        """Publish a draft with an effective date, today or later
        (pricebook-changes.md). From then on the version never changes."""
        if self.is_published:
            raise PublishedVersionError(f"Version {self.number} is already published.")
        if effective_date < timezone.localdate():
            raise ValueError("The effective date must be today or later.")
        if Price.objects.filter(version=self, vehicle_class__pending=True).exists():
            # Its classes are offered only once the catalog switches to them, in the same step.
            raise PublishedVersionError(
                f"Version {self.number} prices classes not offered yet: publish it with apply_size_classes."
            )
        self.status = self.Status.PUBLISHED
        self.effective_date = effective_date
        self.published_at = timezone.now()
        self.save()

    @classmethod
    def current(cls, on=None):
        """The published version in effect on a date (today by default), or
        None before the first one takes effect."""
        on = on or timezone.localdate()
        return (
            cls.objects.filter(status=cls.Status.PUBLISHED, effective_date__lte=on)
            .order_by("-effective_date", "-number")
            .first()
        )

    def condition_service_ids(self):
        """The ids of the services that take a condition level in this version."""
        return set(ConditionService.objects.filter(version=self).values_list("service_id", flat=True))

    def add_on_fit_map(self):
        """{service id: {the ids of the add-ons that go with it}} in this
        version (decision 0106)."""
        fits = {}
        for service_id, add_on_id in AddOnFit.objects.filter(version=self).values_list("service_id", "add_on_id"):
            fits.setdefault(service_id, set()).add(add_on_id)
        return fits

    def add_on_ids_for(self, service):
        """The ids of the add-ons that go with a service in this version."""
        return set(AddOnFit.objects.filter(version=self, service=service).values_list("add_on_id", flat=True))

    def takes_condition_level(self, service):
        """Whether a service takes a condition level in this version: Full
        Detail and Interior Only, the services that cover the interior
        (decision 0103)."""
        return ConditionService.objects.filter(version=self, service=service).exists()

    @classmethod
    @transaction.atomic
    def new_draft(cls, notes=""):
        """A new draft numbered after every existing version, holding a copy of
        the latest published version's prices and rules to edit."""
        last = cls.objects.order_by("-number").first()
        draft = cls.objects.create(number=(last.number + 1) if last else 1, notes=notes)
        source = cls.objects.filter(status=cls.Status.PUBLISHED).order_by("-number").first()
        if source:
            for model in (Price, DerivedPriceRule, ConditionLevel, ConditionService, AddOnFit, PricingRules):
                rows = model.objects.filter(version=source)
                if model is Price:
                    # A retired class or size variant is not priced again.
                    rows = rows.filter(vehicle_class__active=True).exclude(size_variant__active=False)
                for row in rows:
                    row.pk = None
                    row.id = None
                    row._state.adding = True
                    row.version = draft
                    row.save()
        return draft


class VersionContent(models.Model):
    """A row that belongs to one pricebook version and is locked once that
    version is published."""

    version = models.ForeignKey(PricebookVersion, on_delete=models.CASCADE)

    class Meta:
        abstract = True

    def refuse_if_published(self):
        if PricebookVersion.objects.filter(
            pk=self.version_id, status=PricebookVersion.Status.PUBLISHED
        ).exists():
            raise PublishedVersionError("This pricebook version is published and cannot change.")

    def save(self, *args, **kwargs):
        self.refuse_if_published()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self.refuse_if_published()
        return super().delete(*args, **kwargs)


class Service(models.Model):
    """A service the business sells or has sold (data/services.yaml)."""

    class Kind(models.TextChoices):
        MAIN = "main", "Main service"
        ADD_ON = "add_on", "Add-on"
        MAINTENANCE_PLAN = "maintenance_plan", "Maintenance plan"
        CUSTOM = "custom", "Custom line"

    name = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    description = models.TextField(blank=True)
    # Whether it takes a condition level is pricebook data, per version
    # (ConditionService, decision 0103).
    customer_bookable = models.BooleanField(
        default=False, help_text="Offered on the website. Maintenance plans and custom lines are not."
    )
    on_price_list = models.BooleanField(
        default=True, help_text="Off for past services that are no longer priced."
    )
    default_crew_size = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2")], default=1)

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Price(VersionContent):
    """One cell of the price matrix: a service's price and one-person service
    hours (setup and breakdown not included, decision 0058) for a vehicle class and, where it matters, a size variant. A class with no size
    variants, or a service that ignores size, has no size variant."""

    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="prices")
    vehicle_class = models.ForeignKey("vehicles.VehicleClass", on_delete=models.PROTECT)
    size_variant = models.ForeignKey("vehicles.SizeVariant", on_delete=models.PROTECT, null=True, blank=True)
    price = MoneyField()
    # Three places, so a cell such as 4.875 hours is stored exact (decision 0161).
    one_person_service_hours = HoursField(max_digits=6, decimal_places=3)

    history = HistoricalRecords()

    class Meta:
        default_related_name = "prices"
        constraints = [
            models.UniqueConstraint(
                fields=["version", "service", "vehicle_class", "size_variant"],
                nulls_distinct=False,
                name="one_price_per_matrix_cell",
            ),
            models.CheckConstraint(condition=Q(price__gte=0), name="price_not_negative"),
        ]

    def __str__(self):
        size = f", size {self.size_variant.value}" if self.size_variant else ""
        return f"{self.service} / {self.vehicle_class}{size}: {self.price}"

    def save(self, *args, **kwargs):
        check_size_variant_class(self.size_variant, self.vehicle_class_id)
        # A retired class or size variant is kept for history but not priced again.
        if self._state.adding and not self.vehicle_class.active:
            raise ValueError(f"{self.vehicle_class} is retired and cannot be priced.")
        if self._state.adding and self.size_variant and not self.size_variant.active:
            raise ValueError(f"{self.size_variant} is retired and cannot be priced.")
        super().save(*args, **kwargs)


class DerivedPriceRule(VersionContent):
    """A service priced as a percentage of another service for the same vehicle
    class and size variant, taking a percentage of that service's one-person
    service hours: Quarterly Maintenance at 80% of the Full Detail price with
    100% of its hours, and Monthly Maintenance at 50% of the price with 75%
    of the hours (pricing.md, decision 0161)."""

    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")
    base_service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")
    percent = PercentField()
    # Every version before decision 0161 took the base service's hours whole.
    hours_percent = PercentField(default=100)

    history = HistoricalRecords()

    class Meta:
        default_related_name = "derived_price_rules"
        constraints = [
            models.UniqueConstraint(fields=["version", "service"], name="one_derived_rule_per_service")
        ]

    def __str__(self):
        return f"{self.service} = {self.percent}% of {self.base_service}, {self.hours_percent}% of its hours"


class ConditionLevel(VersionContent):
    """One of the three condition levels (the website's service levels) and
    the percentage it adds to the price and service time. A level booked by
    quote has no price: the job is priced by hand, like a vehicle in a class
    booked by quote (decision 0103)."""

    level = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2"), (3, "3")])
    adjustment_percent = PercentField()
    booked_by_quote = models.BooleanField(
        default=False, help_text="No price: the job is quoted by hand, and the website asks for a quote."
    )
    label = models.CharField(max_length=60, blank=True)
    description = models.TextField(blank=True)

    history = HistoricalRecords()

    class Meta:
        default_related_name = "condition_levels"
        ordering = ["level"]
        constraints = [
            models.UniqueConstraint(fields=["version", "level"], name="one_condition_level_per_number"),
            models.CheckConstraint(
                condition=Q(booked_by_quote=False) | Q(adjustment_percent=0),
                name="condition_level_booked_by_quote_adds_nothing",
            ),
        ]

    def __str__(self):
        if self.booked_by_quote:
            return f"Condition level {self.level} (booked by quote)"
        return f"Condition level {self.level} (+{self.adjustment_percent}%)"


class ConditionService(VersionContent):
    """A service that takes a condition level in this version. Only the
    services that cover the interior do: Full Detail and Interior Only
    (decision 0103). Every other service has no condition level at all."""

    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")

    history = HistoricalRecords()

    class Meta:
        default_related_name = "condition_services"
        constraints = [
            models.UniqueConstraint(fields=["version", "service"], name="one_condition_service_per_version")
        ]

    def __str__(self):
        return f"{self.service} takes a condition level"


class AddOnFit(VersionContent):
    """An add-on that goes with a service in this version (decision 0106):
    Carpet Extraction and Seat Extraction with Full Detail and Interior
    Only, Headlight Restoration with Full Detail, Exterior Only and the two
    paint corrections. An add-on goes only with the services listed; the
    control app can add another with a manager's reason."""

    add_on = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")

    history = HistoricalRecords()

    class Meta:
        default_related_name = "add_on_fits"
        constraints = [
            models.UniqueConstraint(fields=["version", "add_on", "service"], name="one_add_on_fit_per_pair")
        ]

    def __str__(self):
        return f"{self.add_on} goes with {self.service}"


class PricingRules(VersionContent):
    """The crew and service-time numbers that go with a pricebook version. The
    full-day flag counts one-person time on site (decision 0058)."""

    version = models.OneToOneField(PricebookVersion, on_delete=models.CASCADE, related_name="rules")
    two_person_time_factor = models.DecimalField(max_digits=4, decimal_places=3)
    service_time_rounding_minutes = models.PositiveSmallIntegerField()
    full_day_time_on_site_hours = HoursField()

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "pricing rules"

    def __str__(self):
        return f"Pricing rules for version {self.version.number}"


class PricedLine(models.Model):
    """The fields a priced line carries, shared by quote lines and appointment
    lines so a booked appointment copies its quote's lines exactly (decision 0059).

    Every value is a copy; the links to the service, promotion, version,
    vehicle class and size variant are for reporting.
    """

    class Kind(models.TextChoices):
        SERVICE = "service", "Service"
        ADD_ON = "add_on", "Add-on"
        CONDITION = "condition", "Condition adjustment"
        CUSTOM = "custom", "Custom line"
        PROMOTION = "promotion", "Promotion"
        # A discount from one of the customer's own pricing rules (decision 0171).
        CUSTOMER_PRICE = "customer_price", "Customer pricing"
        ADJUSTMENT = "adjustment", "On-site adjustment"
        NO_CHARGE = "no_charge", "No charge (gift)"

    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    description = models.CharField(max_length=200)
    # Positive for a charge, negative for a promotion or a no-charge gift.
    amount = MoneyField()
    # Exact: a condition line carries the base hours times its percentage,
    # unrounded (decision 0065), which can need up to seven decimal places.
    one_person_service_hours = HoursField(max_digits=10, decimal_places=7, null=True, blank=True)
    # The vehicle class and size variant as priced, copied so renaming or
    # retiring either never changes a past job.
    vehicle_class_name = models.CharField(max_length=60, blank=True)
    size_variant_value = models.PositiveSmallIntegerField(null=True, blank=True)
    size_variant_label = models.CharField(max_length=100, blank=True)
    condition_level = models.PositiveSmallIntegerField(null=True, blank=True)
    service = models.ForeignKey(Service, on_delete=models.PROTECT, null=True, blank=True)
    promotion = models.ForeignKey("promotions.Promotion", on_delete=models.PROTECT, null=True, blank=True)
    # The customer pricing rule a customer_price line comes from. PROTECT: a
    # rule used on a job is never deleted, only ended (decision 0171).
    customer_price_rule = models.ForeignKey("pricebook.CustomerPriceRule", on_delete=models.PROTECT, null=True, blank=True)
    pricebook_version = models.ForeignKey(PricebookVersion, on_delete=models.PROTECT, null=True, blank=True)
    vehicle_class = models.ForeignKey("vehicles.VehicleClass", on_delete=models.PROTECT, null=True, blank=True)
    size_variant = models.ForeignKey("vehicles.SizeVariant", on_delete=models.PROTECT, null=True, blank=True)

    # The fields copied from a quote line onto an appointment line.
    COPIED_FIELDS = [
        "position",
        "kind",
        "description",
        "amount",
        "one_person_service_hours",
        "vehicle_class_name",
        "size_variant_value",
        "size_variant_label",
        "condition_level",
        "service",
        "promotion",
        "customer_price_rule",
        "pricebook_version",
        "vehicle_class",
        "size_variant",
    ]

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.description}: {self.amount}"


class QuoteChangeError(Exception):
    """Raised on an attempt to change a quote after it was issued."""


class Quote(models.Model):
    """A priced job issued by the server before booking: the price of record
    (decision 0059). The website books with a reference to a quote, never a
    price from the browser, and the quote's lines become the appointment's
    line snapshot. A quote never changes once issued; pricebook.pricing.issue_quote
    creates it.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    pricebook_version = models.ForeignKey(PricebookVersion, on_delete=models.PROTECT, related_name="quotes")
    # What was asked for.
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="+")
    vehicle_class = models.ForeignKey("vehicles.VehicleClass", on_delete=models.PROTECT, related_name="+")
    size_variant = models.ForeignKey(
        "vehicles.SizeVariant", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    condition_level = models.PositiveSmallIntegerField(null=True, blank=True)
    add_ons = models.ManyToManyField(Service, blank=True, related_name="+")
    promotions = models.ManyToManyField("promotions.Promotion", blank=True, related_name="+")
    crew_size = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2")])
    # What it came to.
    total_before_tax = MoneyField()
    # Sales tax at the service address's rate on the day of service
    # (sales-tax.md), or zero when the quote has no address yet. The taxable
    # amount is the total before tax: promotions have already reduced it, and
    # tips are never part of a quote.
    service_address = models.ForeignKey(
        "customers.Address", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    tax_jurisdiction = models.ForeignKey(
        "billing.TaxJurisdiction", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    taxable_amount = MoneyField(default=0)
    state_rate = PercentField(default=0)
    local_rate = PercentField(default=0)
    state_tax = MoneyField(default=0)
    local_tax = MoneyField(default=0)
    # The combined rate and the sum of state and local tax.
    tax_rate = PercentField(default=0)
    sales_tax = MoneyField(default=0)
    tax_needs_check = models.BooleanField(default=False, help_text="The address took its county's rate or has no rate.")
    total = MoneyField()
    # The exact sum of the lines' hours, before the crew factor and rounding.
    one_person_service_hours = HoursField(max_digits=10, decimal_places=7)
    service_minutes = models.PositiveIntegerField(help_text="Service time for the crew.")
    setup_minutes = models.PositiveIntegerField()
    breakdown_minutes = models.PositiveIntegerField()
    time_on_site_minutes = models.PositiveIntegerField()
    full_day = models.BooleanField(help_text="One-person time on site at or above the full-day threshold.")
    # Priced by hand by the owner, not by the pricing engine: a quote
    # request, or a job at a condition level booked by quote (decision 0103).
    # A pricebook change never re-prices it.
    priced_by_hand = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Quote {self.pk}: {self.service} for {self.vehicle_class}, {self.total}"

    def save(self, *args, **kwargs):
        if self.pk and Quote.objects.filter(pk=self.pk).exists():
            raise QuoteChangeError("A quote never changes once issued.")
        super().save(*args, **kwargs)


class QuoteLine(PricedLine):
    """One priced line of a quote."""

    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["service", "add_on", "condition"], amount__gte=0)
                | Q(kind__in=["promotion", "customer_price"], amount__lte=0),
                name="quote_line_amount_sign_matches_kind",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and QuoteLine.objects.filter(pk=self.pk).exists():
            raise QuoteChangeError("A quote never changes once issued.")
        super().save(*args, **kwargs)


class CustomerPriceRule(models.Model):
    """One customer's own price for some services, such as a grandfathered
    price or a friends-and-family discount (decision 0171). The pricing
    engine applies it, in effect on the job's date for the job's vehicle,
    as a customer_price line, one discount to a service at most.

    A rule used on a job is never deleted: ending it sets ends_on. An
    unused one can be deleted."""

    class Kind(models.TextChoices):
        PERCENT_OFF = "percent_off", "Percentage off"
        AMOUNT_OFF = "amount_off", "Dollar amount off"
        SET_PRICE = "set_price", "Set price"

    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="price_rules")
    # Shown on the job line, such as "Grandfathered price".
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # A percentage for percent_off; dollars for amount_off and set_price.
    value = models.DecimalField(max_digits=10, decimal_places=2)
    # Priced services: main services, maintenance plans or add-ons. A set
    # price is for exactly one.
    services = models.ManyToManyField(Service, related_name="+")
    # Every one of the customer's vehicles, those added later included, or
    # only the ones chosen.
    all_vehicles = models.BooleanField(default=True)
    vehicles = models.ManyToManyField("vehicles.Vehicle", blank=True, related_name="+")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords(m2m_fields=[services, vehicles])

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(value__gte=0), name="customer_price_value_not_negative"),
            models.CheckConstraint(
                condition=~Q(kind="percent_off") | Q(value__lte=100), name="customer_price_percent_at_most_100",
            ),
            models.CheckConstraint(
                condition=Q(starts_on__isnull=True) | Q(ends_on__isnull=True) | Q(ends_on__gte=models.F("starts_on")),
                name="customer_price_ends_after_start",
            ),
        ]

    def __str__(self):
        return self.name

    def in_effect_on(self, day):
        return not (self.starts_on and day < self.starts_on) and not (self.ends_on and day > self.ends_on)

    def covers_vehicle(self, vehicle):
        if vehicle is None or not vehicle.active or vehicle.customer_id != self.customer_id:
            return False
        return self.all_vehicles or any(chosen.pk == vehicle.pk for chosen in self.vehicles.all())

    @property
    def is_used(self):
        from appointments.models import AppointmentLine

        return AppointmentLine.objects.filter(customer_price_rule=self).exists() or QuoteLine.objects.filter(customer_price_rule=self).exists()
