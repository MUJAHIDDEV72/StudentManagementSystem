from django.conf import settings
from django.db import models


class Student(models.Model):
    id = models.BigAutoField(primary_key=True)
    roll_no = models.SmallIntegerField(unique=True)
    name = models.CharField(max_length=100)
    admission_mode = models.CharField(max_length=12)
    total_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fee_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        managed = False
        db_table = '"public"."student"'


class StudentAccount(models.Model):
    """Links a Django-authenticated login to one existing student record."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_account")
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="student_account")
    announcements_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "student_account"


class TeacherAccount(models.Model):
    """Marks a Django login as a teacher account, separate from students."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teacher_account")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "teacher_account"


class TeacherEmail(models.Model):
    """Approved email addresses allowed to create and use teacher accounts."""
    id = models.BigAutoField(primary_key=True)
    email = models.EmailField(max_length=254, unique=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = '\"public\".\"teacher_emails\"'


class Subject(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        managed = False
        db_table = '"public"."subject"'


class Mark(models.Model):
    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, db_column="student_id", on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, db_column="subject_id", on_delete=models.CASCADE)
    marks = models.SmallIntegerField()
    max_marks = models.SmallIntegerField(default=100)

    class Meta:
        managed = False
        db_table = '"public"."mark"'
        unique_together = (("student", "subject"),)


class AssessmentMark(models.Model):
    YEAR_CHOICES = ((1, "1st Year"), (2, "2nd Year"), (3, "3rd Year"), (4, "4th Year"))
    SEMESTER_CHOICES = ((1, "Semester 1"), (2, "Semester 2"))
    EXAM_TYPE_CHOICES = (("MID1", "Mid 1"), ("MID2", "Mid 2"), ("SEMESTER", "Semester Exam"))

    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, db_column="student_id", on_delete=models.CASCADE, related_name="assessment_marks")
    subject = models.ForeignKey(Subject, db_column="subject_id", on_delete=models.CASCADE, related_name="assessment_marks")
    academic_year = models.SmallIntegerField(choices=YEAR_CHOICES)
    semester = models.SmallIntegerField(choices=SEMESTER_CHOICES)
    exam_type = models.CharField(max_length=10, choices=EXAM_TYPE_CHOICES)
    marks = models.SmallIntegerField()
    max_marks = models.SmallIntegerField(default=100)

    class Meta:
        db_table = "student_assessment_mark"
        unique_together = (("student", "subject", "academic_year", "semester", "exam_type"),)


class Attendance(models.Model):
    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, db_column="student_id", on_delete=models.CASCADE)
    date = models.DateField()
    present = models.BooleanField(default=True)

    class Meta:
        managed = False
        db_table = '"public"."attendance"'
        unique_together = (("student", "date"),)


class Announcement(models.Model):
    CATEGORY_CHOICES = (
        ("events", "Events"),
        ("technical", "Technical events"),
        ("timetable", "Timetables"),
        ("exam_update", "Exam updates"),
    )

    id = models.BigAutoField(primary_key=True)
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES)
    title = models.CharField(max_length=150)
    description = models.TextField()
    attachment = models.FileField(upload_to="announcements/%Y/%m/", blank=True, null=True)
    event_date = models.DateField(null=True, blank=True)
    posted_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "announcement"
        ordering = ("-posted_on", "-id")


class Complaint(models.Model):
    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="complaints")
    content = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    email_sent = models.BooleanField(default=False)

    class Meta:
        db_table = "student_complaint"
        ordering = ("-submitted_at", "-id")


class FacultyFeedback(models.Model):
    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="faculty_feedback")
    faculty_name = models.CharField(max_length=100)
    rating = models.SmallIntegerField()
    comments = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "faculty_feedback"
        ordering = ("-submitted_at", "-id")
