from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="Student",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("roll_no", models.SmallIntegerField(unique=True)),
                ("name", models.CharField(max_length=100)),
                ("admission_mode", models.CharField(max_length=12)),
                ("total_fee", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ("fee_paid", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
            ],
            options={"db_table": '"public"."student"', "managed": False},
        ),
        migrations.CreateModel(
            name="StudentAccount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("student", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="student_account", to="students.student")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="student_account", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table": "student_account"},
        ),
    ]
