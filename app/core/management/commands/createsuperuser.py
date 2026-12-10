"""Django's createsuperuser, which also asks which staff member the account
is for, or none (decision 0166). core comes before django.contrib.auth in
INSTALLED_APPS, so this one is used."""

from django.contrib.auth.management.commands import createsuperuser
from django.core.management.base import CommandError

from staff.accounts import link, without_account


class Command(createsuperuser.Command):
    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument("--staff", help='The staff member\'s name, or "none". Asked for when left out.')

    def handle(self, *args, **options):
        answer = options.pop("staff", None)
        if answer is None and options["interactive"] and self.stdin.isatty():
            member = self.ask()
        else:
            member = self.find(answer or "none")
        newest = self.UserModel.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        super().handle(*args, **options)
        user = self.UserModel.objects.filter(pk__gt=newest).order_by("pk").first()
        if user is None:
            return
        if member is None:
            self.stdout.write("Not linked to a staff member.")
        else:
            link(member, user, reason="manage.py createsuperuser")
            self.stdout.write(f"Linked to staff member {member}.")

    def find(self, name):
        """The staff member of that name, or None for "none"."""
        if name.strip().lower() == "none":
            return None
        found = list(without_account().filter(name__iexact=name.strip()))
        if len(found) != 1:
            raise CommandError(f"{len(found)} active staff members without an account are named {name!r}.")
        return found[0]

    def ask(self):
        members = list(without_account())
        if not members:
            return None
        self.stdout.write("Which staff member is this account for?")
        for number, member in enumerate(members, 1):
            self.stdout.write(f"  {number}. {member}")
        self.stdout.write("  0. None: not a staff member")
        while True:
            answer = input("Number: ").strip()
            if answer.isdecimal() and int(answer) <= len(members):
                return members[int(answer) - 1] if int(answer) else None
            self.stderr.write(f"Type a number from 0 to {len(members)}.")
