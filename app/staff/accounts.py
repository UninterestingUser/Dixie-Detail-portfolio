"""Which control app account is which staff member's (decision 0166)."""

from django.utils import timezone

from .models import StaffMember


def without_account():
    """The active staff members a new account could belong to."""
    return StaffMember.objects.filter(active=True, user=None)


def link(member, user, reason=""):
    """Make user this staff member's control app account."""
    member.user = user
    if reason:
        member._change_reason = reason
    member.save(update_fields=["user"])


def missing():
    """[(member, is the default staff, their next booked job or None)] for
    the default staff member and everyone assigned to a job booked for today
    or later, when they have no control app account."""
    from appointments.models import Appointment

    from .authorization import default_staff
    from .models import Assignment

    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    jobs = {}
    for assignment in Assignment.objects.filter(
        staff_member__user=None, appointment__status=Appointment.Status.BOOKED, appointment__scheduled_start__gte=today,
    ).select_related("staff_member", "appointment").order_by("appointment__scheduled_start"):
        jobs.setdefault(assignment.staff_member, assignment.appointment)
    default = default_staff()
    if default is not None and default.user_id is None:
        jobs.setdefault(default, None)
    return [(member, member == default, job) for member, job in jobs.items()]
