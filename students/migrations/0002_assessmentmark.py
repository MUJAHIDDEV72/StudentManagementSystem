from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("students", "0001_studentaccount")]

    operations = [
        migrations.CreateModel(
            name="Subject",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=100, unique=True)),
            ],
            options={"db_table": '"public"."subject"', "managed": False},
        ),
        migrations.CreateModel(
            name="AssessmentMark",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("academic_year", models.SmallIntegerField(choices=[(1, "1st Year"), (2, "2nd Year"), (3, "3rd Year"), (4, "4th Year")])),
                ("semester", models.SmallIntegerField(choices=[(1, "Semester 1"), (2, "Semester 2")])),
                ("exam_type", models.CharField(choices=[("MID1", "Mid 1"), ("MID2", "Mid 2"), ("SEMESTER", "Semester Exam")], max_length=10)),
                ("marks", models.SmallIntegerField()),
                ("max_marks", models.SmallIntegerField(default=100)),
                ("student", models.ForeignKey(db_column="student_id", on_delete=django.db.models.deletion.CASCADE, related_name="assessment_marks", to="students.student")),
                ("subject", models.ForeignKey(db_column="subject_id", on_delete=django.db.models.deletion.CASCADE, related_name="assessment_marks", to="students.subject")),
            ],
            options={
                "db_table": "student_assessment_mark",
                "unique_together": {("student", "subject", "academic_year", "semester", "exam_type")},
            },
        ),
    ]
