"""Monthly Maintenance at 75% of the Full Detail hours and two people at 75%
of the one-person service time (decision 0161): load_pricebook makes the
change a draft, and its publish review lists every booked job whose time
changes, flags a broken scheduling rule, and takes the new time or keeps
the booked time, job by job, without touching a price or a line."""

import datetime
import io
from decimal import Decimal

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import RepricingDecision
from calendars.events import job_link
from calendars.models import SyncTask
from pricebook.models import DerivedPriceRule, PricebookVersion, PricingRules
from pricebook.publishing import affected_jobs
from vehicles.models import SizeVariant, Vehicle, VehicleClass

from .fixtures import JobsTestCase, local, open_day


def old_rules(version):
    """Give a published version the rules before decision 0161, written
    below its lock: two people at 60%, Monthly with the Full Detail hours."""
    PricingRules.objects.filter(version=version).update(two_person_time_factor=Decimal("0.6"))
    DerivedPriceRule.objects.filter(version=version, service__name="Monthly Maintenance").update(hours_percent=Decimal("100"))


class CrewTimeReviewTests(JobsTestCase):
    def setUp(self):
        super().setUp()
        old_rules(PricebookVersion.objects.get(number=1))
        full_size = VehicleClass.objects.get(name="Full-size")
        self.three_rows = SizeVariant.objects.get(vehicle_class=full_size, value=3)
        self.big = Vehicle.objects.create(customer=self.customer, year=2020, make="Acme", model="Big", color="white",
                                          vehicle_class=full_size, size_variant=self.three_rows)
        days = sorted({open_day(n) for n in (30, 33, 36, 39)})
        crew_of_two = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1, crew_size=2)
        # Booked under version 1's old rules.
        self.monthly_job = booking.book(self.customer, self.vehicle, local(days[0]),
                                        booking.JobInputs(self.monthly, self.crossover, self.two_rows), address=self.address)
        self.pair = booking.book(self.customer, self.vehicle, local(days[1]), crew_of_two, address=self.address)
        self.alone = booking.book(self.customer, self.vehicle, local(days[2]),
                                  booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 2, [self.seats]), address=self.address)
        # Two jobs on one day: the second ends at closing, 6:00 PM, as booked.
        self.morning = booking.book(self.customer, self.vehicle, local(days[3]), crew_of_two, address=self.address)
        self.afternoon = booking.book(self.customer, self.big, local(days[3], 13, 30),
                                      booking.JobInputs(self.full_detail, full_size, self.three_rows, 1, crew_size=2), address=self.address)
        output = io.StringIO()
        call_command("load_pricebook", stdout=output)
        self.output = output.getvalue()
        self.draft = PricebookVersion.objects.get(number=2)
        self.url = reverse("pricebook-publish", args=[2])
        self.today = timezone.localdate().isoformat()

    def minutes(self, job):
        job.refresh_from_db()
        return job.service_minutes, job.time_on_site_minutes

    def test_load_pricebook_makes_the_change_a_draft(self):
        self.assertFalse(self.draft.is_published)
        self.assertIn("Two-person time factor: version 1 has 0.6, the file 0.75", self.output)
        self.assertIn("Monthly Maintenance hours (% of Full Detail): version 1 has 100, the file 75", self.output)
        self.assertIn("Monthly Maintenance / Full-size size 3: version 1 has $165.00 and 6.5 hours, the file $165 and 4.875 hours", self.output)
        self.assertEqual(self.draft.rules.two_person_time_factor, Decimal("0.75"))

    def test_the_jobs_as_booked_under_the_old_rules(self):
        # 60% of 4 hours is 2.4, rounded to 2.5, plus 15 + 15 minutes.
        self.assertEqual(self.minutes(self.monthly_job), (150, 180))
        self.assertEqual(self.minutes(self.pair), (150, 180))
        # 60% of 6.5 is 3.9, rounded to 4: 1:30 PM to 6:00 PM.
        self.assertEqual(self.minutes(self.afternoon), (240, 270))

    def test_the_review_lists_every_job_whose_time_changes(self):
        jobs = {job.appointment: job for job in affected_jobs(self.draft, timezone.localdate())}
        self.assertEqual(set(jobs), {self.monthly_job, self.pair, self.morning, self.afternoon})
        # The one-person RAV4 job doesn't change.
        self.assertNotIn(self.alone, jobs)
        monthly = jobs[self.monthly_job]
        self.assertEqual((monthly.booked_service_minutes, monthly.booked_time_on_site_minutes), (150, 180))
        self.assertEqual((monthly.new_service_minutes, monthly.new_time_on_site_minutes), (135, 165))
        self.assertEqual((monthly.booked_total, monthly.new_total), (Decimal("125.00"), Decimal("125.00")))
        self.assertFalse(monthly.price_choice)
        self.assertEqual(monthly.time_rules_broken, [])
        pair = jobs[self.pair]
        self.assertEqual((pair.new_service_minutes, pair.new_time_on_site_minutes), (180, 210))
        afternoon = jobs[self.afternoon]
        self.assertEqual((afternoon.new_service_minutes, afternoon.new_time_on_site_minutes), (300, 330))
        self.assertTrue(any(reason.startswith("Closing time: With 2 jobs the day would run to 7:00") for reason in afternoon.time_rules_broken),
                        afternoon.time_rules_broken)

    def test_the_review_screen(self):
        page = self.client.get(self.url, {"effective_date": self.today})
        self.assertContains(page, "4 booked jobs on or after")
        self.assertContains(page, "Service time 2 hours 30 min → 2 hours 15 min; time on site 3 hours → 2 hours 45 min (2 people)")
        self.assertContains(page, "Take new time (2 hours 45 min)")
        self.assertContains(page, "One-person service time changes from 4 hours to 3 hours")
        self.assertNotRegex(page.content.decode(), r"\d\.\d+ hour")
        self.assertContains(self.client.get(reverse("pricebook-version", args=[2])), "A job of 8 hours or more on site for one person is a full day.")
        self.assertContains(page, "Keep booked time (3 hours)")
        self.assertContains(page, "With the new time: Closing time")
        self.assertContains(page, "The price stays $125.00.")
        self.assertContains(page, "Take new time for all and publish")
        self.assertNotContains(page, "Use new prices for all")

    def test_publish_takes_the_new_time_by_default_and_keeps_it_where_asked(self):
        lines = [(line.amount, line.one_person_service_hours) for line in self.monthly_job.lines.all()]
        before = SyncTask.objects.get(link=job_link(self.monthly_job)).version
        self.client.post(self.url, {"effective_date": self.today, "publish": "yes", f"time-{self.pair.pk}": "keep"})
        self.draft.refresh_from_db()
        self.assertTrue(self.draft.is_published)
        self.assertEqual(self.minutes(self.monthly_job), (135, 165))
        self.assertEqual(self.minutes(self.pair), (150, 180))
        self.assertEqual(self.minutes(self.morning), (180, 210))
        self.assertEqual(self.minutes(self.afternoon), (300, 330))
        self.assertEqual(self.minutes(self.alone), (360, 420))
        # Prices and lines stay as booked; the calendar event is pushed again.
        self.assertEqual(self.monthly_job.total_before_tax, Decimal("125.00"))
        self.assertEqual([(line.amount, line.one_person_service_hours) for line in self.monthly_job.lines.all()], lines)
        self.assertGreater(SyncTask.objects.get(link=job_link(self.monthly_job)).version, before)
        log = {d.appointment_id: (d.choice, d.time_choice, d.old_time_on_site_minutes, d.new_time_on_site_minutes)
               for d in RepricingDecision.objects.all()}
        self.assertEqual(log[self.monthly_job.pk], ("keep", "new", 180, 165))
        self.assertEqual(log[self.pair.pk], ("keep", "keep", 180, 180))
        self.assertNotIn(self.alone.pk, log)
        self.assertContains(self.client.get(reverse("pricebook-version", args=[2])), "take new time: 3 hours to 2 hours 45 min on site")

    def test_take_new_time_for_all(self):
        self.client.post(self.url, {"effective_date": self.today, "all_time": "new", f"time-{self.pair.pk}": "keep"})
        self.assertTrue(PricebookVersion.objects.get(number=2).is_published)
        self.assertEqual(self.minutes(self.pair), (180, 210))
        self.assertEqual(self.minutes(self.monthly_job), (135, 165))

    def test_use_new_price_is_refused_where_only_the_time_changes(self):
        self.client.post(self.url, {"effective_date": self.today, "all": "use_new", f"time-{self.pair.pk}": "keep"})
        self.pair.refresh_from_db()
        # The pair's lines and quote stay as booked, and it keeps its booked time.
        self.assertEqual(self.pair.quote.pricebook_version.number, 1)
        self.assertEqual(self.minutes(self.pair), (150, 180))
        self.assertEqual(set(RepricingDecision.objects.values_list("choice", flat=True)), {"keep"})

    def test_a_crew_change_after_publishing_uses_the_new_rules(self):
        self.client.post(self.url, {"effective_date": self.today, "publish": "yes", f"time-{self.monthly_job.pk}": "keep"})
        # Kept at its booked 2.5 hours; one person then takes 75% of the
        # Full Detail hours, 3, and two people 75% of that, 2.25.
        booking.change_crew_size(self.monthly_job, 1)
        self.assertEqual(self.minutes(self.monthly_job), (180, 240))
        booking.change_crew_size(self.monthly_job, 2)
        self.assertEqual(self.minutes(self.monthly_job), (135, 165))
        booking.change_crew_size(self.alone, 2)
        # 5.9 hours: 75% is 4.425, rounded to 4.5, plus 15 + 15 minutes.
        self.assertEqual(self.minutes(self.alone), (270, 300))
        self.assertEqual(self.alone.total_before_tax, Decimal("355.00"))


class NewRulesTests(JobsTestCase):
    """Under the rules in data/ (decision 0161)."""

    def test_two_monthly_jobs_still_share_a_day(self):
        day = open_day(30)
        inputs = booking.JobInputs(self.monthly, self.crossover, self.two_rows)
        first = booking.book(self.customer, self.vehicle, local(day), inputs, address=self.address)
        self.assertEqual((first.crew_size, first.time_on_site_minutes), (2, 165))
        # 8:00 to 10:45; the second starts after the 60-minute minimum buffer.
        self.assertEqual(booking.rules_broken(inputs, [local(day, 12)], address=self.address), [])
        second = booking.book(self.customer, self.vehicle, local(day, 12), inputs, address=self.address)
        self.assertEqual(second.time_on_site_minutes, 165)
        self.assertEqual(booking.rules_broken(inputs, [local(day, 12)], address=self.address, appointment=second), [])

    def test_the_rav4_reference_job_is_unchanged_for_one_person(self):
        job = booking.book(self.customer, self.vehicle, local(open_day(30)),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 2, [self.seats]), address=self.address)
        self.assertEqual((job.service_minutes, job.time_on_site_minutes, job.total_before_tax), (360, 420, Decimal("355.00")))
        self.assertFalse(job.quote.full_day)

    def test_two_people_on_a_medium_full_detail_at_level_2(self):
        job = booking.book(self.customer, self.vehicle, local(open_day(30)),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 2, crew_size=2), address=self.address)
        self.assertEqual((job.service_minutes, job.time_on_site_minutes), (195, 225))
