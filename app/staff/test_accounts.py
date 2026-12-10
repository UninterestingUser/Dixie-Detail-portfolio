"""The link from a staff record to its control app account (decision 0166):
only an explicit change to it changes it, whatever saves the record, and
every change is in the record's history with who or what made it. Every name
is made up."""

import io
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db.models import ProtectedError
from django.urls import reverse

from appointments import booking
from control import action_items
from control.fixtures import JobsTestCase, local, open_day
from scheduling.models import SchedulingSettings
from staff.authorization import assign_crew
from staff.models import StaffMember

PASSWORD = "an-invented-password-1"


class AccountTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("admin", password=PASSWORD)

    def assert_linked(self, member=None, user=None):
        member = member or self.owner
        self.assertEqual(StaffMember.objects.get(pk=member.pk).user, user or self.owner_user)

    def job(self, *crew, days=10):
        job = booking.book(self.customer, self.vehicle, local(open_day(days)),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        if crew:
            assign_crew(job, crew, training_reason="Training", by_manager=True)
        return job


class EverySaveKeepsTheLinkTests(AccountTestCase):
    """The importer's is in importer.tests."""

    def test_the_start_point_set_and_cleared(self):
        url = reverse("staff-start-point", args=[self.owner.pk])
        with mock.patch("control.staff_views.census.geocode", return_value={"latitude": 35.3, "longitude": -84.7}):
            self.client.post(url, {"line1": "100 Sample Rd", "city": "Calhoun", "state": "TN", "zip_code": "37309"})
        self.owner.refresh_from_db()
        self.assertIsNotNone(self.owner.start_latitude)
        self.assert_linked()
        self.client.post(url, {"clear": "yes"})
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.start_latitude)
        self.assert_linked()

    def test_authorizations_crews_and_the_default_staff(self):
        self.client.post(reverse("authorization", args=[self.helper.pk, self.full_detail.pk]), {"authorized": "on"})
        self.assertTrue(self.helper.authorizations.exists())
        self.job(self.owner, self.helper)
        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.owner)
        self.assert_linked()
        self.assert_linked(self.helper, self.helper_user)

    def test_commands_that_load_data_or_run_on_the_server(self):
        for command in (["migrate"], ["load_pricebook"], ["delete_test_records"], ["clean_public_api"]):
            with self.subTest(command=command):
                call_command(*command, stdout=io.StringIO())
                self.assert_linked()
                self.assert_linked(self.helper, self.helper_user)


class DjangoAdminTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.url = reverse("admin:staff_staffmember_change", args=[self.owner.pk])

    def form(self, member, **changes):
        """The fields as the page shows them now, the hidden ones included."""
        form = self.client.get(reverse("admin:staff_staffmember_change", args=[member.pk])).context["adminform"].form
        data = {name: form[name].value() for name in form.fields}
        data["initial-user"] = form["user"].value()
        data.update(changes)
        return {name: "" if value is None else value for name, value in data.items() if value is not False}

    def save(self, data):
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302, response.content)
        self.owner.refresh_from_db()

    def test_the_page_carries_the_link_it_was_opened_with_and_no_delete_button(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'name="initial-user"')
        self.assertNotContains(page, 'id="delete_id_user"')

    def test_saving_another_field_keeps_the_link(self):
        self.save(self.form(self.owner, name="Owner Renamed"))
        self.assertEqual(self.owner.name, "Owner Renamed")
        self.assert_linked()

    def test_a_page_opened_before_the_link_was_made_doesnt_clear_it(self):
        StaffMember.objects.filter(pk=self.owner.pk).update(user=None)
        stale = self.form(self.owner, name="Owner Renamed")
        StaffMember.objects.filter(pk=self.owner.pk).update(user=self.owner_user)
        self.save(stale)
        self.assertEqual(self.owner.name, "Owner Renamed")
        self.assert_linked()

    def test_an_explicit_change_clears_and_sets_it_with_who_did_it(self):
        self.save(self.form(self.owner, user=""))
        self.assertIsNone(self.owner.user)
        self.save(self.form(self.owner, user=self.owner_user.pk))
        self.assert_linked()
        linked, cleared = self.owner.history.all()[:2]
        self.assertEqual([(row.user_id, row.history_user) for row in (linked, cleared)],
                         [(self.owner_user.pk, self.admin), (None, self.admin)])
        page = self.client.get(reverse("admin:staff_staffmember_history", args=[self.owner.pk]))
        self.assertContains(page, "Control app account")

    def test_saving_the_account_keeps_the_link(self):
        url = reverse("admin:auth_user_change", args=[self.owner_user.pk])
        form = self.client.get(url).context["adminform"].form
        response = self.client.post(url, {
            "username": "owner", "first_name": "Owner", "is_active": "on",
            "date_joined_0": form["date_joined"].value().strftime("%Y-%m-%d"), "date_joined_1": "08:00:00",
            "last_login_0": "", "last_login_1": "",
        })
        self.assertEqual(response.status_code, 302, response.content)
        self.owner_user.refresh_from_db()
        self.assertEqual(self.owner_user.first_name, "Owner")
        self.assert_linked()


class DeletingAnAccountTests(AccountTestCase):
    """Until decision 0166 this emptied the link with no history, and took
    the account's own entries in Django admin's log with it."""

    def test_a_linked_account_cant_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.owner_user.delete()
        self.client.force_login(self.admin)
        self.client.post(reverse("admin:auth_user_delete", args=[self.owner_user.pk]), {"post": "yes"})
        self.client.post(reverse("admin:auth_user_changelist"),
                         {"action": "delete_selected", "_selected_action": [self.owner_user.pk], "post": "yes"})
        self.assert_linked()

    def test_the_history_outlives_the_account_that_made_it(self):
        other = get_user_model().objects.create_superuser("other", password=PASSWORD)
        self.client.force_login(other)
        url = reverse("admin:staff_staffmember_change", args=[self.second_helper.pk])
        response = self.client.post(url, {"name": "Helper Two", "role": "helper", "pay_type": "family_helper", "active": "on",
                                          "user": self.admin.pk, "initial-user": ""})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(LogEntry.objects.count(), 1)
        other.delete()
        self.assertEqual(LogEntry.objects.count(), 0)
        self.assertEqual(self.second_helper.history.first().user_id, self.admin.pk)


class AddingAnAccountTests(AccountTestCase):
    def add(self, **changes):
        self.client.force_login(self.admin)
        data = {"username": "new", "usable_password": "true", "password1": PASSWORD, "password2": PASSWORD, **changes}
        return self.client.post(reverse("admin:auth_user_add"), data)

    def test_it_asks_which_staff_member_or_none(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("admin:auth_user_add"))
        self.assertEqual([label for _, label in page.context["adminform"].form.fields["staff"].choices],
                         ["Choose one", "None: not a staff member", "Helper Two"])
        self.assertEqual(self.add().status_code, 200, "an answer is required")
        self.assertFalse(get_user_model().objects.filter(username="new").exists())

    def test_the_answer_links_it_with_who_did_it(self):
        self.assertEqual(self.add(staff=self.second_helper.pk).status_code, 302)
        self.assert_linked(self.second_helper, get_user_model().objects.get(username="new"))
        self.assertEqual(self.second_helper.history.first().history_user, self.admin)

    def test_none_links_nobody(self):
        self.assertEqual(self.add(staff="none").status_code, 302)
        self.assertFalse(StaffMember.objects.filter(user__username="new").exists())

    def command(self, *args):
        output = io.StringIO()
        call_command("createsuperuser", "--noinput", "--username", "new", "--email", "", *args, stdout=output)
        return output.getvalue()

    def test_createsuperuser_links_and_says_what_did_it(self):
        self.assertIn("Linked to staff member Helper Two.", self.command("--staff", "helper two"))
        self.assert_linked(self.second_helper, get_user_model().objects.get(username="new"))
        self.assertEqual(self.second_helper.history.first().history_change_reason, "manage.py createsuperuser")

    def test_createsuperuser_with_none_or_a_wrong_name(self):
        with self.assertRaises(CommandError):
            self.command("--staff", "Owner Person")  # Has an account already.
        self.assertFalse(get_user_model().objects.filter(username="new").exists())
        self.assertIn("Not linked to a staff member.", self.command("--staff", "none"))

    def test_createsuperuser_asks(self):
        terminal = mock.Mock(isatty=lambda: True)
        with mock.patch("builtins.input", side_effect=["9", "1", "new", ""]), \
                mock.patch("getpass.getpass", return_value=PASSWORD):
            call_command("createsuperuser", stdin=terminal, stdout=io.StringIO(), stderr=io.StringIO())
        self.assert_linked(self.second_helper, get_user_model().objects.get(username="new"))


class HistoryTests(AccountTestCase):
    def test_a_change_outside_a_request_names_the_command(self):
        with mock.patch("sys.argv", ["/srv/app/manage.py", "shell", "-c", "secret words"]):
            self.owner.user = None
            self.owner.save()
        row = self.owner.history.first()
        self.assertEqual((row.user_id, row.history_user, row.history_change_reason), (None, None, "manage.py shell"))


class MissingLinkShownTests(AccountTestCase):
    def found(self):
        return {item.who: item for item in action_items.items() if item.kind == "no_account"}

    def test_the_staff_screens(self):
        page = self.client.get(reverse("staff"))
        self.assertContains(page, "Control app account: owner")
        self.assertContains(page, "No control app account", count=1)
        self.assertContains(self.client.get(reverse("staff-member", args=[self.second_helper.pk])), "No control app account")
        page = self.client.get(reverse("staff-member", args=[self.owner.pk]))
        self.assertContains(page, "Control app account: owner")
        link = reverse("admin:staff_staffmember_change", args=[self.owner.pk])
        self.assertNotContains(page, link)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("staff-member", args=[self.owner.pk])), link)

    def test_alerts_flags_the_default_staff_member(self):
        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.owner)
        self.assertEqual(self.found(), {})
        self.owner.user = None
        self.owner.save()
        item = self.found()["Owner Person"]
        self.assertEqual((item.group, item.title, item.url),
                         ("system", "No control app account", reverse("staff-member", args=[self.owner.pk])))
        self.assertIn("the default staff member", item.detail)
        self.assertContains(self.client.get(reverse("alerts")), "No control app account")

    def test_alerts_flags_whoever_is_assigned_to_an_upcoming_job_once(self):
        self.assertEqual(self.found(), {})
        first = self.job(self.owner, self.second_helper)
        second = self.job(self.second_helper, days=20)
        self.assertEqual(list(self.found()), ["Helper Two"])
        for job in (first, second):
            job.status = job.Status.CANCELED
            job.save()
        self.assertEqual(self.found(), {})
