from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0006_studentaccount_announcements_read_at"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name="student",
                    name="roll_no",
                    field=models.BigIntegerField(unique=True),
                ),
            ],
        ),
    ]
