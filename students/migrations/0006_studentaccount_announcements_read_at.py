from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0005_announcement_attachment"),
    ]

    operations = [
        migrations.AddField(
            model_name="studentaccount",
            name="announcements_read_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
