"""The next step of a job, for Today and the job's own screen (decisions 0178
and 0179): the one main button, and how far along the job is. Both screens
draw it with _step_button.html and _rail.html."""

from dataclasses import dataclass

from appointments.models import Appointment
from billing import payments


@dataclass
class Step:
    label: str
    state: str = ""  # done, next or neither
    when: object = None


@dataclass
class NextStep:
    act: str  # arrived, departed (shown as Completed), payment, or "" for none
    label: str
    steps: list


def steps_of(job):
    """Arrived, Completed, Paid (decision 0178): On my way is never one of them."""
    is_completed = job.status == Appointment.Status.COMPLETED
    steps = [Step("Arrived", when=job.arrived_at), Step("Completed", when=job.departed_at), Step("Paid", when=job.paid_at)]
    done = [job.arrived_at is not None, is_completed, job.paid_at is not None]
    waiting = next((place for place, is_done in enumerate(done) if not is_done and not any(done[place:])), None)
    for place, step in enumerate(steps):
        step.state = "done" if done[place] else "next" if place == waiting else ""
    return steps


def next_step(job, owed=None):
    """What to do next on the job, or None for one that is canceled or only
    requested. Pass owed when the balance is already worked out."""
    if job.status == Appointment.Status.BOOKED:
        act, label = ("arrived", "Arrived") if job.arrived_at is None else ("departed", "Completed")
    elif job.status == Appointment.Status.COMPLETED:
        owed = payments.balance(job) if owed is None else owed
        act, label = ("payment", "Take payment") if owed > 0 and job.paid_at is None else ("", "")
    else:
        return None
    return NextStep(act, label, steps_of(job))
