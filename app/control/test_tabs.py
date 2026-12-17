"""The five tabs, the Alerts badge, the Admin list, the screens that moved and
the date and time formatters (docs/guides/control-app-ui.md)."""

import datetime
import re
from decimal import Decimal

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from billing.models import TaxJurisdiction, TaxRate
from core import formats

from .fixtures import JobsTestCase
from .tabs import TABS, tab_for

# Screens with no tab: signing in, the install files and the phone fallback.
NO_TAB = {"home", "sign-in", "sign-out", "manifest", "service-worker", "offline", "phone-fallback",
          # The year, make and model dropdowns, reloaded on any tab's screen.
          "vehicle-picker"}


def tab_bar(page):
    return page.content.decode().split('<nav class="tabbar"')[1].split("</nav>")[0]


class TabTests(JobsTestCase):
    def test_each_tab_opens_and_shows_as_the_current_one(self):
        for tab in TABS:
            with self.subTest(tab=tab.key):
                page = self.client.get(reverse(tab.url_name))
                self.assertEqual(page.status_code, 200)
                bar = tab_bar(page)
                self.assertEqual(bar.count("<a "), 5)
                current = re.search(r'data-tab="([a-z]+)"[^>]*aria-current="page"', bar)
                self.assertEqual(current.group(1), tab.key)

    def test_the_tabs_are_in_order_with_their_icons_and_labels(self):
        bar = tab_bar(self.client.get(reverse("schedule")))
        self.assertEqual(re.findall(r"#([a-z_]+)\"", bar), ["calendar_month", "group", "sell", "notifications", "settings"])
        self.assertEqual(re.findall(r"<span>([A-Z][a-z]+)", bar), ["Schedule", "Customers", "Price", "Alerts", "Admin"])
        sprite = open(__import__("django.contrib.staticfiles.finders", fromlist=["find"]).find("control/icons/nav-icons.svg")).read()
        for tab in TABS:
            self.assertIn(f'<symbol id="{tab.icon}"', sprite)

    def test_every_screen_belongs_to_a_tab(self):
        from control.urls import urlpatterns

        control = {pattern.name for pattern in urlpatterns} - NO_TAB
        missing = sorted(name for name in control if tab_for(name) is None)
        self.assertEqual(missing, [])

    def test_a_screen_under_a_tab_marks_that_tab(self):
        for name, args, tab in (
            ("customer", [self.customer.pk], "customers"),
            ("catalog", [], "price"),
            ("gift-cards", [], "price"),
            ("requests", [], "alerts"),
            ("texts-settings", [], "admin"),
            ("staff", [], "admin"),
            ("payment-settings", [], "admin"),
            ("quo-contacts", [], "admin"),
        ):
            with self.subTest(name=name):
                bar = tab_bar(self.client.get(reverse(name, args=args)))
                self.assertRegex(bar, rf'data-tab="{tab}"[^>]*aria-current="page"')

    def test_the_price_and_alerts_tabs_link_the_screens_that_move_there(self):
        price = self.client.get(reverse("price"))
        for name in ("pricebook", "review-queue", "gift-cards"):
            self.assertContains(price, f'href="{reverse(name)}"')
        self.assertContains(price, f'action="{reverse("catalog")}"')
        alerts = self.client.get(reverse("alerts"))
        for name in ("requests", "customer-matches", "unpaid-jobs", "unmatched-payments"):
            self.assertContains(alerts, f'href="{reverse(name)}"')
        self.assertContains(alerts, "All clear.")


class OldAddressTests(JobsTestCase):
    def test_screens_that_moved_redirect(self):
        for old, new in (
            ("/account/", reverse("settings")),
            ("/settings/texts/templates/", reverse("texts-settings") + "#wording"),
            ("/services/", reverse("staff")),
        ):
            with self.subTest(old=old):
                self.assertRedirects(self.client.get(old), new, fetch_redirect_response=False)
                self.assertEqual(self.client.get(old, follow=True).status_code, 200)

    def test_every_other_old_address_still_opens_its_screen(self):
        for path in (
            "/schedule/", "/customers/", "/customers/new/", "/pricebook/", "/catalog/", "/gift-cards/", "/open-times/",
            "/requests/", "/review/", "/payments/unpaid/", "/payments/unmatched/", "/account/notifications/",
            "/account/payments/", "/settings/scheduling/", "/settings/location/", "/settings/texts/", "/sales-tax/",
            "/settings/sign-in-lockouts/", "/staff/", "/reviews/", "/reports/time-on-site/",
            "/settings/texts/templates/booking_confirmation/", "/settings/texts/notes/full_detail/",
            f"/staff/{self.owner.pk}/", f"/services/{self.full_detail.pk}/",
        ):
            with self.subTest(path=path):
                # The pricebook opens on its current version, as before.
                self.assertEqual(self.client.get(path, follow=True).status_code, 200)


class BadgeTests(JobsTestCase):
    def pending_rate(self):
        place = TaxJurisdiction.objects.create(state="TN", name="Sample City", kind=TaxJurisdiction.Kind.CITY)
        return TaxRate.objects.create(jurisdiction=place, state_rate=Decimal("7"), local_rate=Decimal("2.75"),
                                      effective_from=timezone.localdate() + datetime.timedelta(days=30))

    def alerts_tab(self):
        bar = tab_bar(self.client.get(reverse("customers")))
        return re.search(r'<a [^>]*data-tab="alerts".*?</a>', bar, re.S).group(0)

    def test_no_open_items_looks_like_any_other_tab(self):
        tab = self.alerts_tab()
        self.assertNotIn("has-alerts", tab)
        self.assertIn("data-badge hidden", tab)
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 0})

    def test_open_items_highlight_the_tab_with_a_count_that_clears(self):
        rate = self.pending_rate()
        tab = self.alerts_tab()
        self.assertIn('class="has-alerts"', tab)
        self.assertRegex(tab, r'<span class="tab-badge" data-badge>1</span>')
        self.assertIn(", 1 open", tab)
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 1})
        rate.approved_at = timezone.now()
        rate.save()
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 0})
        self.assertNotIn("has-alerts", self.alerts_tab())

    def test_the_count_is_never_cached_and_needs_sign_in(self):
        response = self.client.get(reverse("alerts-count"))
        self.assertIn("no-cache", response.headers["Cache-Control"])
        self.client.logout()
        self.assertEqual(self.client.get(reverse("alerts-count")).status_code, 302)

    def test_the_action_items_is_on_alerts_not_the_schedule(self):
        self.pending_rate()
        page = self.client.get(reverse("alerts"))
        self.assertContains(page, "<strong>New sales tax rate</strong>")
        self.assertContains(self.client.get(page.context["alerts"]["groups"][-1]["items"][0].url), "Sample City")
        self.assertNotContains(self.client.get(reverse("schedule")), "New sales tax rate")


class AdminTests(JobsTestCase):
    def test_the_settings_are_grouped_with_a_line_on_each(self):
        page = self.client.get(reverse("settings")).content.decode()
        headings = re.findall(r"<h2 id=\"group-\d\">([^<]+)</h2>", page)
        self.assertEqual(headings, ["Business", "Customers and messages", "Money", "People and security"])
        names = re.findall(r'class="row nav-row" href="[^"]+"><span><strong>([^<]+)</strong>', page)
        self.assertEqual(names, ["Scheduling settings", "Location settings", "Sales tax", "Time on site", "Texts",
                                 "Notifications", "Contacts in Quo", "Reviews", "Payments", "Staff", "Sign-in lockouts"])
        self.assertNotIn("Open times", page)
        self.assertNotIn("Review queue", page)

    @override_settings(TEXTS_MODE="test", TEXTS_QUIET_START="20:00", TEXTS_QUIET_END="08:00", PAYMENTS_LIVE=False)
    def test_texts_and_payments_say_their_state(self):
        page = self.client.get(reverse("settings"))
        self.assertContains(page, "Test mode · quiet 8 PM–8 AM")
        self.assertContains(page, "Payments live: off")
        self.assertContains(page, "Up to date")
        self.assertContains(page, "None in force")

    def test_a_helper_sees_only_the_settings_for_everyone(self):
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("settings"))
        for name in ("Location settings", "Reviews", "Sign-in lockouts"):
            self.assertNotContains(page, f"<strong>{name}</strong>")
        self.assertContains(page, "<strong>Texts</strong>")


class FormatTests(SimpleTestCase):
    def test_dates_are_date_first_sized_to_the_room(self):
        year = timezone.localdate().year
        day = datetime.date(year, 12, 19)
        weekday = f"{day:%A}"
        self.assertEqual(formats.long_date(day), f"Dec 19 – {weekday}")
        self.assertEqual(formats.short_date(day), f"Dec 19 – {weekday[:3]}")
        self.assertEqual(formats.long_date(datetime.date(2025, 12, 19)), "Dec 19, 2025 – Friday")

    def test_a_moment_is_shown_in_eastern_time(self):
        moment = datetime.datetime(2026, 12, 19, 2, 30, tzinfo=datetime.UTC)
        self.assertEqual(formats.short_date(moment)[:6], "Dec 18")
        self.assertEqual(formats.clock(moment), "9:30 PM")

    def test_times(self):
        self.assertEqual(formats.clock(datetime.time(8, 0)), "8:00 AM")
        self.assertEqual(formats.clock(datetime.time(12, 5)), "12:05 PM")
        self.assertEqual(formats.clock(datetime.time(0, 0)), "12:00 AM")
        self.assertEqual(formats.short_clock(datetime.time(20, 0)), "8 PM")
        self.assertEqual(formats.button_clock(datetime.time(8, 30)), "8:30")
        self.assertEqual(formats.button_clock(datetime.time(13, 0)), "1:00")
        self.assertEqual(formats.short_clock(datetime.time(20, 30)), "8:30 PM")
        self.assertEqual(formats.clock(None), "")
