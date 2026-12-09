from django.db import migrations, models
import django.db.models.deletion


class CreateModelIfMissing(migrations.operations.base.Operation):
    """Create a model table unless a compatible table is already present."""

    reduces_to_sql = True
    reversible = True

    def __init__(self, model_name, state_operation):
        self.model_name = model_name
        self.state_operation = state_operation

    def state_forwards(self, app_label, state):
        # SeparateDatabaseAndState builds an intermediate state for each DB op.
        self.state_operation.state_forwards(app_label, state)

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        connection = schema_editor.connection
        table_name = model._meta.db_table

        with connection.cursor() as cursor:
            existing_tables = connection.introspection.table_names(cursor)
            if table_name in existing_tables:
                existing_columns = {
                    column.name
                    for column in connection.introspection.get_table_description(cursor, table_name)
                }
                required_columns = {field.column for field in model._meta.local_fields}
                missing_columns = required_columns - existing_columns
                if missing_columns:
                    missing = ", ".join(sorted(missing_columns))
                    raise RuntimeError(
                        f"Cannot adopt existing table {table_name!r}; "
                        f"it is missing required column(s): {missing}."
                    )
                return

        schema_editor.create_model(model)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        # Keep existing tables and data when a migration is reversed.
        pass

    def describe(self):
        return f"Create {self.model_name} table if it does not already exist"

    @property
    def migration_name_fragment(self):
        return f"create_{self.model_name.lower()}_if_missing"

    def deconstruct(self):
        return (
            self.__class__.__name__,
            [],
            {"model_name": self.model_name, "state_operation": self.state_operation},
        )


announcement_state = migrations.CreateModel(
    name="Announcement",
    fields=[
        ("id", models.BigAutoField(primary_key=True, serialize=False)),
        ("category", models.CharField(choices=[("events", "Events"), ("technical", "Technical events"), ("timetable", "Timetables"), ("exam_update", "Exam updates")], max_length=12)),
        ("title", models.CharField(max_length=150)),
        ("description", models.TextField()),
        ("event_date", models.DateField(blank=True, null=True)),
        ("posted_on", models.DateTimeField(auto_now_add=True)),
    ],
    options={"db_table": "announcement", "ordering": ("-posted_on", "-id")},
)

complaint_state = migrations.CreateModel(
    name="Complaint",
    fields=[
        ("id", models.BigAutoField(primary_key=True, serialize=False)),
        ("content", models.TextField()),
        ("submitted_at", models.DateTimeField(auto_now_add=True)),
        ("email_sent", models.BooleanField(default=False)),
        ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="complaints", to="students.student")),
    ],
    options={"db_table": "student_complaint", "ordering": ("-submitted_at", "-id")},
)

feedback_state = migrations.CreateModel(
    name="FacultyFeedback",
    fields=[
        ("id", models.BigAutoField(primary_key=True, serialize=False)),
        ("faculty_name", models.CharField(max_length=100)),
        ("rating", models.SmallIntegerField()),
        ("comments", models.TextField(blank=True)),
        ("submitted_at", models.DateTimeField(auto_now_add=True)),
        ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="faculty_feedback", to="students.student")),
    ],
    options={"db_table": "faculty_feedback", "ordering": ("-submitted_at", "-id")},
)


class Migration(migrations.Migration):
    dependencies = [("students", "0002_assessmentmark")]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[CreateModelIfMissing("Announcement", announcement_state)],
            state_operations=[announcement_state],
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[CreateModelIfMissing("Complaint", complaint_state)],
            state_operations=[complaint_state],
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[CreateModelIfMissing("FacultyFeedback", feedback_state)],
            state_operations=[feedback_state],
        ),
    ]
