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


class Attendance(models.Model):
    id = models.BigAutoField(primary_key=True)
    student = models.ForeignKey(Student, db_column="student_id", on_delete=models.CASCADE)
    date = models.DateField()
    present = models.BooleanField(default=True)

    class Meta:
        managed = False
        db_table = '"public"."attendance"'
        unique_together = (("student", "date"),)
