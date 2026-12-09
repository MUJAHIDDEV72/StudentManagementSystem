from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0004_teacheraccount"),
    ]

    operations = [
        migrations.AddField(
            model_name="announcement",
            name="attachment",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="announcements/%Y/%m/",
            ),
        ),
    ]
