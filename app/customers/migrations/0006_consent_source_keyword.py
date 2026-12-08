"""Consent from a carrier keyword is labeled as one (decision 0162)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('customers', '0005_test_flag_and_consent_wording'),
    ]

    operations = [
        migrations.AlterField(
            model_name='consent',
            name='source',
            field=models.CharField(choices=[('web_form', 'Website booking form'), ('phone', 'Asked on the phone'), ('text_reply', 'Text keyword (STOP or START)'), ('import', 'Imported')], max_length=20),
        ),
    ]
