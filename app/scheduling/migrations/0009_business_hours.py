# Business hours, booking policies and two jobs a day (decision 0158).
#
# Each day's list of start times becomes a Latest start: the first job of a
# day can start every half hour from the Open time to it. Today's lists are
# every half hour from Open (08:00, 08:30, 09:00 with Open 08:00), so the
# latest of them keeps the same bookable times. A different-hours date
# without its own list took the weekday's start times within its hours; its
# Latest start is the latest of those. The minimum notice and the furthest
# date keep their values, in days. Jobs per day and the services that share
# a day go: a day now holds at most two jobs of any services. The minimum
# buffer between jobs is set to 60 minutes.

from django.db import migrations, models


def latest_start_from_start_times(apps, schema_editor):
    OpenWeekday = apps.get_model("scheduling", "OpenWeekday")
    DateException = apps.get_model("scheduling", "DateException")
    weekdays = {}
    for row in OpenWeekday.objects.all():
        weekdays[row.weekday] = row
        if row.is_open:
            row.latest_start = max(row.start_times) if row.start_times else row.opens_at
            row.save(update_fields=["latest_start"])
    for row in DateException.objects.filter(kind="hours"):
        starts = row.start_times
        if not starts:
            weekday = weekdays.get(row.date.weekday())
            starts = [time for time in (weekday.start_times if weekday and weekday.is_open else [])
                      if row.opens_at <= time < row.closes_at]
        row.latest_start = max(starts) if starts else row.opens_at
        row.save(update_fields=["latest_start"])


def start_times_from_latest_start(apps, schema_editor):
    """Back again: every half hour from Open to Latest start."""
    import datetime

    def half_hours(first, last):
        times, minutes = [], first.hour * 60 + first.minute
        while minutes <= last.hour * 60 + last.minute:
            times.append(datetime.time(minutes // 60, minutes % 60))
            minutes += 30
        return times

    OpenWeekday = apps.get_model("scheduling", "OpenWeekday")
    DateException = apps.get_model("scheduling", "DateException")
    for model in (OpenWeekday, DateException):
        for row in model.objects.exclude(latest_start=None).exclude(opens_at=None):
            row.start_times = half_hours(row.opens_at, row.latest_start)
            row.save(update_fields=["start_times"])


def sixty_minute_buffer(apps, schema_editor):
    apps.get_model("scheduling", "SchedulingSettings").objects.update(minimum_gap_minutes=60)


LEAD_HELP = "How much notice is required before an appointment? Two days means no same-day or next-day appointments."
WINDOW_HELP = "How far ahead an appointment can be booked."


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0008_setting_wording"),
    ]

    operations = [
        # Latest start, from today's start times.
        migrations.AddField(model_name="openweekday", name="latest_start", field=models.TimeField(blank=True, null=True)),
        migrations.AddField(model_name="historicalopenweekday", name="latest_start", field=models.TimeField(blank=True, null=True)),
        migrations.AddField(model_name="dateexception", name="latest_start", field=models.TimeField(blank=True, null=True)),
        migrations.AddField(model_name="historicaldateexception", name="latest_start", field=models.TimeField(blank=True, null=True)),
        migrations.RunPython(latest_start_from_start_times, start_times_from_latest_start),
        migrations.RemoveField(model_name="openweekday", name="start_times"),
        migrations.RemoveField(model_name="historicalopenweekday", name="start_times"),
        migrations.RemoveField(model_name="dateexception", name="start_times"),
        migrations.RemoveField(model_name="historicaldateexception", name="start_times"),
        # Booking policies: the same values, in days.
        migrations.RenameField(model_name="schedulingsettings", old_name="minimum_notice_days", new_name="lead_time"),
        migrations.RenameField(model_name="historicalschedulingsettings", old_name="minimum_notice_days", new_name="lead_time"),
        migrations.RenameField(model_name="schedulingsettings", old_name="furthest_bookable_days", new_name="scheduling_window"),
        migrations.RenameField(model_name="historicalschedulingsettings", old_name="furthest_bookable_days", new_name="scheduling_window"),
        migrations.AlterField(model_name="schedulingsettings", name="lead_time", field=models.PositiveSmallIntegerField(help_text=LEAD_HELP)),
        migrations.AlterField(model_name="historicalschedulingsettings", name="lead_time", field=models.PositiveSmallIntegerField(help_text=LEAD_HELP)),
        migrations.AlterField(model_name="schedulingsettings", name="scheduling_window", field=models.PositiveSmallIntegerField(help_text=WINDOW_HELP)),
        migrations.AlterField(model_name="historicalschedulingsettings", name="scheduling_window", field=models.PositiveSmallIntegerField(help_text=WINDOW_HELP)),
        migrations.AddField(
            model_name="schedulingsettings", name="lead_time_unit",
            field=models.CharField(choices=[("hours", "Hours"), ("days", "Days")], default="days", max_length=6),
        ),
        migrations.AddField(
            model_name="historicalschedulingsettings", name="lead_time_unit",
            field=models.CharField(choices=[("hours", "Hours"), ("days", "Days")], default="days", max_length=6),
        ),
        migrations.AddField(
            model_name="schedulingsettings", name="scheduling_window_unit",
            field=models.CharField(choices=[("days", "Days"), ("months", "Months")], default="days", max_length=6),
        ),
        migrations.AddField(
            model_name="historicalschedulingsettings", name="scheduling_window_unit",
            field=models.CharField(choices=[("days", "Days"), ("months", "Months")], default="days", max_length=6),
        ),
        # Two jobs a day, of any services.
        migrations.RemoveField(model_name="schedulingsettings", name="jobs_per_day"),
        migrations.RemoveField(model_name="historicalschedulingsettings", name="jobs_per_day"),
        migrations.DeleteModel(name="HistoricalSharedService"),
        migrations.DeleteModel(name="SharedService"),
        migrations.RunPython(sixty_minute_buffer, migrations.RunPython.noop),
    ]
