from django.db import migrations
from django.utils import timezone

REASON = "As it was when this history began"


def record(apps, schema_editor):
    """Start each staff member's history with the record as it is, so the
    first change after this shows what it changed from (decision 0166)."""
    StaffMember = apps.get_model("staff", "StaffMember")
    History = apps.get_model("staff", "HistoricalStaffMember")
    names = [field.attname for field in StaffMember._meta.concrete_fields]
    now = timezone.now()
    History.objects.bulk_create([
        History(history_date=now, history_type="~", history_change_reason=REASON, **{name: getattr(member, name) for name in names})
        for member in StaffMember.objects.all()
    ])


class Migration(migrations.Migration):

    dependencies = [
        ("staff", "0005_account_link_history"),
    ]

    operations = [migrations.RunPython(record, migrations.RunPython.noop)]
