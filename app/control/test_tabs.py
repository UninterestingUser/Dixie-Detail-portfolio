"""The shell (docs/guides/control-app-ui.md, decision 0176): the tabs, the
sidebar, the top bar, the Alerts count on the bell and in the sidebar, More
and what Find a setting looks in, the screens that moved, and the formatters
for dates, times and lengths of time."""

import datetime
import re
from decimal import Decimal
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from billing.models import TaxJurisdiction, TaxRate
from core import formats
from core.scheduling import format_job_hours, format_minutes

from .fixtures import JobsTestCase
from .tabs import PLACES, TABS, place_for, tab_for
from .templatetags.control import duration, hours_duration

# Screens with no tab: signing in, the install files and the phone fallback.
NO_TAB = {"home", "sign-in", "sign-out", "manifest", "service-worker", "offline", "phone-fallback",
          # The year, make and model dropdowns, reloaded on any tab's screen.
          "vehicle-picker"}


def tab_bar(page):
    return page.content.decode().split('<nav class="tabbar"')[1].split("</nav>")[0]


def sidebar(page):
    return page.content.decode().split('<nav class="side"')[1].split("</nav>")[0]


def top_bar(page):
    return page.content.decode().split('<header class="topbar">')[1].split("</header>")[0]


def marked(bar):
    """The address each link marked as the current one opens."""
    return re.findall(r'<a [^>]*href="([^"]+)"[^>]*aria-current="page"', bar)


class TabTests(JobsTestCase):
    def test_each_tab_opens_and_shows_as_the_current_one(self):
        for tab in TABS:
            with self.subTest(tab=tab.key):
                page = self.client.get(reverse(tab.url_name))
                self.assertEqual(page.status_code, 200)
                bar = tab_bar(page)
                self.assertEqual(bar.count("<a "), 5)
                self.assertEqual(marked(bar), [reverse(tab.url_name)])
                self.assertEqual(marked(sidebar(page)), [reverse(tab.url_name)])

    def test_the_tabs_are_in_order_with_their_icons_and_labels(self):
        bar = tab_bar(self.client.get(reverse("schedule")))
        self.assertEqual(re.findall(r"#([a-z_]+)\"", bar), ["today", "calendar_month", "add", "group", "menu"])
        self.assertEqual(re.findall(r"<span>([A-Z][a-z]+)", bar), ["Today", "Schedule", "Book", "Customers", "More"])

    def test_every_icon_the_shell_and_more_use_is_in_the_sprite(self):
        from django.contrib.staticfiles import finders

        sprite = open(finders.find("control/icons/nav-icons.svg")).read()
        for name in ("settings", "catalog", "schedule"):
            for icon in set(re.findall(r"nav-icons[^#\"]*#([a-z_]*)\"", self.client.get(reverse(name)).content.decode())):
                with self.subTest(icon=icon):
                    self.assertIn(f'<symbol id="{icon}"', sprite)

    def test_the_sidebar_lists_the_places_in_order(self):
        bar = sidebar(self.client.get(reverse("schedule")))
        links = re.findall(r'<a (?:class="[^"]*" )?href="([^"]+)"', bar)
        self.assertEqual(links, [reverse(name) for name in (
            "home", "check-availability", "today", "schedule", "customers", "alerts", "unpaid-jobs", "unmatched-payments", "gift-cards",
            "pricebook", "catalog", "settings")])
        self.assertEqual(re.findall(r"<p>([^<]+)</p>", bar), ["Money", "Pricing"])

    def test_every_screen_belongs_to_a_place(self):
        from control.urls import urlpatterns

        control = {pattern.name for pattern in urlpatterns} - NO_TAB
        self.assertEqual(sorted(name for name in control if place_for(name) is None), [])
        # Every place is under a tab, except Alerts, which is the bell.
        self.assertEqual([key for key, place in PLACES.items() if place.tab not in {tab.key for tab in TABS}], ["alerts"])

    def test_a_screen_marks_its_tab_and_its_place_in_the_sidebar(self):
        for name, args, tab, place in (
            ("customer", [self.customer.pk], "customers", "customers"),
            ("appointment-new", [self.customer.pk], "check-availability", "check-availability"),
            ("catalog", [], "settings", "catalog"),
            ("review-queue", [], "settings", "catalog"),
            ("gift-cards", [], "settings", "gift-cards"),
            ("unpaid-jobs", [], "settings", "unpaid-jobs"),
            ("unmatched-payments", [], "settings", "unmatched-payments"),
            ("pricebook-version", [1], "settings", "pricebook"),
            ("requests", [], None, "alerts"),
            ("customer-matches", [], None, "alerts"),
            ("texts-settings", [], "settings", "settings"),
            ("staff", [], "settings", "settings"),
            ("payment-settings", [], "settings", "settings"),
            ("quo-contacts", [], "settings", "settings"),
        ):
            with self.subTest(name=name):
                page = self.client.get(reverse(name, args=args))
                self.assertEqual(marked(tab_bar(page)), [reverse(tab)] if tab else [])
                self.assertEqual(marked(sidebar(page)), [reverse(place)])
                # The bell is marked in place of a tab.
                self.assertEqual(marked(top_bar(page)), [reverse("alerts")] if place == "alerts" else [])
        self.assertIsNone(tab_for("alerts"))

    def test_the_top_bar_has_back_the_title_search_and_the_bell(self):
        page = self.client.get(reverse("texts-settings"))
        bar = top_bar(page)
        self.assertIn(f'<a class="iconbtn back" href="{reverse("settings")}" aria-label="Back to More"', bar)
        self.assertIn("<h1>Texts</h1>", bar)
        self.assertIn(f'role="search" action="{reverse("customers")}" method="get"', bar)
        self.assertIn('data-tab="alerts"', bar)
        # A tab's own screen has no back arrow.
        self.assertNotIn("iconbtn back", top_bar(self.client.get(reverse("customers"))))
        # Its search finds a customer.
        self.assertContains(self.client.get(reverse("customers"), {"q": "0101"}), "Pat Example")

    def test_each_screen_has_one_title(self):
        for name in ("schedule", "check-availability", "customers", "settings", "alerts", "requests", "unpaid-jobs",
                     "unmatched-payments", "gift-cards", "catalog", "sales-tax", "scheduling-settings"):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                self.assertEqual(page.content.decode().count("<h1"), 1)
                self.assertIn("<h1>", top_bar(page))

    def test_signed_out_there_is_no_tab_bar_sidebar_or_bell(self):
        self.client.logout()
        page = self.client.get(reverse("sign-in"))
        for part in ('class="tabbar"', 'class="side"', 'data-tab="alerts"', 'role="search"'):
            self.assertNotContains(page, part)
        self.assertContains(page, "no-tabbar")

    def test_price_and_alerts_still_link_their_screens(self):
        # The Price tab's screens are under More, Pricebook, Vehicles and Gift cards.
        more, vehicles = self.client.get(reverse("settings")), self.client.get(reverse("catalog"))
        for page, names in ((more, ("price", "pricebook", "gift-cards", "catalog")),
                            (vehicles, ("review-queue", "rules", "vehicle-classes", "differences", "approvals"))):
            for name in names:
                self.assertContains(page, f'href="{reverse(name)}"')
        alerts = self.client.get(reverse("alerts"))
        for name in ("requests", "customer-matches", "unpaid-jobs", "unmatched-payments"):
            self.assertContains(alerts, f'class="row nav-row line" href="{reverse(name)}"')
        self.assertContains(alerts, "All clear.")

    @override_settings(TEXTS_MODE="off")
    def test_texts_off_is_said_in_one_line_on_every_screen(self):
        for name in ("schedule", "settings", "customers"):
            self.assertContains(self.client.get(reverse(name)),
                                f'<strong>Texts are off.</strong> <a href="{reverse("texts-settings")}">Texts</a></p>')
        with override_settings(TEXTS_MODE="test"):
            self.assertContains(self.client.get(reverse("schedule")), "<strong>Texts are in test mode.</strong>")


class OldAddressTests(JobsTestCase):
    def test_screens_that_moved_redirect(self):
        for old, new in (
            ("/account/", reverse("settings")),
            ("/settings/texts/templates/", reverse("texts-settings") + "#wording"),
            ("/services/", reverse("staff")),
            ("/price/", reverse("check-availability")),
            ("/price/?year=2019&add_ons=1&add_ons=2", reverse("check-availability") + "?year=2019&add_ons=1&add_ons=2"),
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

    def alerts_links(self):
        """Alerts in the top bar (the bell) and in the sidebar."""
        page = self.client.get(reverse("customers"))
        links = [re.findall(r'<a [^>]*data-tab="alerts".*?</a>', bar, re.S) for bar in (top_bar(page), sidebar(page))]
        self.assertEqual([len(found) for found in links], [1, 1])
        return [found[0] for found in links]

    def test_with_nothing_open_both_counts_are_hidden(self):
        for link in self.alerts_links():
            self.assertRegex(link, r"data-badge [^>]*hidden>0<")
            self.assertIn(f'data-count-url="{reverse("alerts-count")}"', link)
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 0})

    def test_open_items_show_on_both_and_clear(self):
        rate = self.pending_rate()
        for link in self.alerts_links():
            self.assertIn('<span class="count" data-badge aria-hidden="true">1</span>', link)
            self.assertRegex(link, r"data-badge-words>, 1 open<")
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 1})
        rate.approved_at = timezone.now()
        rate.save()
        self.assertEqual(self.client.get(reverse("alerts-count")).json(), {"count": 0})
        for link in self.alerts_links():
            self.assertRegex(link, r"data-badge [^>]*hidden>0<")

    def test_the_count_is_never_cached_and_needs_sign_in(self):
        response = self.client.get(reverse("alerts-count"))
        self.assertIn("no-cache", response.headers["Cache-Control"])
        self.client.logout()
        self.assertEqual(self.client.get(reverse("alerts-count")).status_code, 302)

    def test_the_action_items_is_on_alerts_not_the_schedule(self):
        self.pending_rate()
        page = self.client.get(reverse("alerts"))
        self.assertContains(page, "<strong>New tax rate</strong>")
        self.assertContains(self.client.get(page.context["alerts"]["groups"][-1]["items"][0].url), "Sample City")
        self.assertNotContains(self.client.get(reverse("schedule")), "New tax rate")


def found_by(page, typed):
    """The rows Find a setting leaves for what is typed, as app.js does."""
    rows = re.findall(r'<li data-setting="([^"]+)">.*?<strong>([^<]+)</strong>', page.content.decode(), re.S)
    return [name for text, name in rows if all(word in text.lower() for word in typed.lower().split())]


class MoreTests(JobsTestCase):
    def rows(self):
        """{name: value} of each row on More."""
        html = self.client.get(reverse("settings")).content.decode()
        found = re.findall(r'<strong>([^<]+)</strong>(?:<span class="val[^"]*">([^<]*)</span>)?', html.split('class="morecols"')[1].split("</main>")[0])
        return dict(found)

    def test_the_rows_are_grouped_as_in_the_design(self):
        page = self.client.get(reverse("settings")).content.decode()
        self.assertEqual(re.findall(r'<h2 id="group-\w+">([^<]+)</h2>', page),
                         ["Money", "Pricing", "Website", "Messages", "Business", "Team", "You"])
        self.assertEqual(list(self.rows()), [
            "Unpaid", "Stripe payments", "Gift cards", "Sales tax", "Payments", "Price check", "Pricebook", "Promotions", "Vehicles",
            "Requests", "Matches", "Reviews", "Texts", "Consent", "Quo contacts", "Notifications",
            "Schedule", "Locations", "Time on site", "Staff", "Lockouts", "owner", "Opens on", "Sign out"])

    def test_the_version_is_under_you(self):
        page = self.client.get(reverse("settings")).content.decode()
        self.assertIn("Version 2.0", page.split('id="group-you"')[1])
        self.client.force_login(self.helper_user)
        self.assertContains(self.client.get(reverse("settings")), "Version 2.0", count=1)

    @override_settings(TEXTS_MODE="test", PAYMENTS_LIVE=False)
    def test_each_row_says_its_value(self):
        rows = self.rows()
        for name, value in {
            "Unpaid": "None", "Stripe payments": "None", "Gift cards": "$0.00 out", "Sales tax": "Up to date", "Payments": "Not live",
            "Pricebook": "Version 1", "Promotions": "None", "Vehicles": "All classified", "Requests": "None", "Matches": "None", "Reviews": "0 shown",
            "Texts": "Test mode", "Consent": "None", "Notifications": "Off", "Schedule": "Mon–Sat · 2-day lead",
            "Locations": "No home base", "Time on site": "None", "Staff": "3 active", "Lockouts": "None", "Price check": "",
        }.items():
            with self.subTest(name=name):
                self.assertEqual(rows[name], value)

    def test_open_requests_are_counted(self):
        from publicapi.models import QuoteRequest

        QuoteRequest.objects.create(reference="Q-INVENT1", customer=self.customer)
        page = self.client.get(reverse("settings"))
        self.assertContains(page, '<span class="val">1 open</span><span class="count" aria-hidden="true">1</span>')

    def test_a_helper_sees_only_the_rows_for_everyone(self):
        managers = set(self.rows())
        self.client.force_login(self.helper_user)
        self.assertEqual(managers - set(self.rows()) - {"owner"}, {"Locations", "Reviews", "Lockouts", "Promotions"})

    def test_django_admin_is_for_superusers(self):
        self.assertNotIn("Django admin", self.rows())
        self.owner_user.is_superuser = self.owner_user.is_staff = True
        self.owner_user.save()
        self.assertIn("Django admin", self.rows())

    def test_every_row_opens(self):
        html = self.client.get(reverse("settings")).content.decode().split('class="morecols"')[1]
        for url in re.findall(r'<a class="row nav-row line" href="([^"]+)"', html):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, follow=True).status_code, 200)

    def test_find_a_setting_looks_in_names_and_keywords(self):
        page = self.client.get(reverse("settings"))
        for typed, names in {
            "quiet hours": ["Texts"], "lead time": ["Schedule"], "booking rules": ["Schedule"], "Texts": ["Texts"], "home base": ["Locations"],
            "digest": ["Notifications"], "override": ["Vehicles"], "surcharge": ["Pricebook"], "nothing like it": [],
        }.items():
            with self.subTest(typed=typed):
                self.assertEqual(found_by(page, typed), names)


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

    def test_a_length_of_time_is_hours_and_minutes(self):
        for minutes, text in {
            0: "0 min", 25: "25 min", 60: "1 hour", 90: "1 hour 30 min", 354: "5 hours 54 min", 420: "7 hours", 450: "7 hours 30 min",
        }.items():
            with self.subTest(minutes=minutes):
                self.assertEqual(format_minutes(minutes), text)
                self.assertEqual(duration(minutes), text)

    def test_stored_hours_show_to_the_nearest_minute(self):
        for hours, text in {"8": "8 hours", "10.00": "10 hours", "7.5": "7 hours 30 min", "4.875": "4 hours 53 min", "0.25": "15 min"}.items():
            with self.subTest(hours=hours):
                self.assertEqual(format_job_hours(Decimal(hours)), text)
                self.assertEqual(hours_duration(Decimal(hours)), text)


class DecimalHourTests(SimpleTestCase):
    """No screen writes hours itself: a length of time goes through
    format_minutes, and a table's hours through format_table_hours."""

    def test_no_template_prints_stored_hours(self):
        folder = Path(__file__).parent / "templates/control"
        found = {}
        for path in folder.glob("*.html"):
            for shown in re.findall(r"{{[^}]*hours[^}]*}}", path.read_text()):
                if "duration" not in shown and "table_hours" not in shown and "quiet_hours" not in shown:
                    found.setdefault(path.name, set()).add(shown.strip("{} "))
        self.assertEqual(found, {
            # A draft's box, filled by format_table_hours or with what was typed.
            "_price_table.html": {"price.hours_box"},
            # A percentage of another service's hours.
            "pricebook_version.html": {"rule.hours_percent|percent", "rule.hours_box"},
            # How many hours ahead the banner looks: a whole number.
            "_unconfirmed_banner.html": {"unconfirmed_soon.hours"},
            # How many rows of hours the day has.
            "schedule.html": {"hours|length"},
        })

    def test_no_view_puts_decimals_before_hours(self):
        for path in [*Path(__file__).parent.glob("*.py"), Path(__file__).parent.parent / "pricebook/publishing.py"]:
            if path.name.startswith("test"):
                continue
            with self.subTest(path=path.name):
                self.assertNotRegex(path.read_text(), r"hours[^}\n]*:g}|/ 60:[.g]")
