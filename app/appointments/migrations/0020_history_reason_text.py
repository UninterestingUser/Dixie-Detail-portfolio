from django.db import migrations, models


class Migration(migrations.Migration):
    """The change history's reason as text, not 100 characters: a job's log
    says what changed, the price and time before and after, and the reason
    (decision 0188). PostgreSQL changes the type without rewriting the table,
    and the code before it still reads and writes the column."""

    dependencies = [
        ('appointments', '0019_typed_total'),
    ]

    operations = [
        migrations.AlterField(
            model_name='historicalappointment',
            name='history_change_reason',
            field=models.TextField(null=True),
        ),
    ]
