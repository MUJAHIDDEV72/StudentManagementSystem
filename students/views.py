import json
import logging
import random
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError, transaction
from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone

from .models import Announcement, AssessmentMark, Attendance, Complaint, FacultyFeedback, Mark, Student, StudentAccount, Subject, TeacherAccount, TeacherEmail

MOTIVATIONAL_QUOTES = (
    "Small steps every day lead to remarkable progress.",
    "Your effort today is building the opportunities of tomorrow.",
    "Stay curious, keep learning, and trust your progress.",
    "Every challenge is a chance to grow stronger.",
    "Consistency turns goals into achievements.",
)

TEACHER_QUOTES = (
    "A good teacher inspires the questions that lead to discovery.",
    "Every student can grow when guidance meets opportunity.",
    "Teaching is the work of helping others see what they can become.",
    "Small moments of encouragement can make a lasting difference.",
    "Great classrooms are built on curiosity, patience, and care.",
)

FACULTY_SUBJECTS = ("English Graphics", "Python", "AI Tools", "Maths")

ANNOUNCEMENT_ATTACHMENT_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp", "doc", "docx", "ppt", "pptx", "xls", "xlsx"}
MAX_ANNOUNCEMENT_ATTACHMENT_BYTES = 10 * 1024 * 1024

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# Temporary display date requested for the semester exam; update when the official date is known.
DEFAULT_SEMESTER_EXAM_DATE = date(2027, 1, 20)
TIMETABLE_LINE = re.compile(
    r"^\s*(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*[|,]\s*"
    r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})\s*[|,]\s*(.+?)\s*$",
    re.IGNORECASE,
)


def next_period_from_timetable(announcement, now=None):
    """Read timetable rows formatted as: Monday | 09:00-10:00 | Python."""
    if not announcement:
        return None
    now = now or timezone.localtime()
    periods = []
    for line in announcement.description.splitlines():
        match = TIMETABLE_LINE.match(line)
        if not match:
            continue
        weekday, start_text, end_text, subject = match.groups()
        try:
            start = datetime.strptime(start_text, "%H:%M").time()
            end = datetime.strptime(end_text, "%H:%M").time()
        except ValueError:
            continue
        if start >= end:
            continue
        periods.append((WEEKDAYS.index(weekday.title()), start, end, subject.strip()))

    if not periods:
        return None

    today_index = now.weekday()
    now_time = now.time().replace(tzinfo=None)
    todays = sorted((start, end, subject) for day, start, end, subject in periods if day == today_index)
    current_end = next((end for start, end, _ in todays if start <= now_time < end), None)
    candidates = []
    for offset in range(7):
        day_index = (today_index + offset) % 7
        day_periods = sorted((start, end, subject) for day, start, end, subject in periods if day == day_index)
        for start, end, subject in day_periods:
            if offset == 0:
                threshold = current_end if current_end is not None else now_time
                if start < threshold or (current_end is None and start <= threshold):
                    continue
            candidates.append((offset, start, subject))
        if candidates:
            offset, start, subject = candidates[0]
            day_label = "Today" if offset == 0 else "Tomorrow" if offset == 1 else (now.date() + timedelta(days=offset)).strftime("%A")
            return {"subject": subject, "when": f"{day_label} · {datetime.combine(now.date(), start).strftime('%I:%M %p').lstrip('0')}"}
    return None


def motivational_quote():
    return random.choice(MOTIVATIONAL_QUOTES)


def teacher_motivational_quote():
    return random.choice(TEACHER_QUOTES)


def registration_response(request, error_message=None, status=200):
    fields = ("roll_no", "name", "admission_mode", "total_fee", "fee_paid")
    values = {field: request.POST.get(field, "") for field in fields}
    return render(request, "index.html", {"values": values, "error_message": error_message, "motivational_quote": motivational_quote()}, status=status)


def home(request):
    return render(request, "role_select.html")


def teacher_placeholder(request):
    if request.user.is_authenticated:
        try:
            request.user.teacher_account
            return redirect("teacher-dashboard")
        except TeacherAccount.DoesNotExist:
            pass
    return redirect("teacher-login")


@require_http_methods(["GET", "POST"])
def teacher_signup(request):
    error_message = None
    values = {"name": "", "email": ""}
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().casefold()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")
        values = {"name": name, "email": email}

        try:
            approved_email = TeacherEmail.objects.filter(email__iexact=email).exists()
        except DatabaseError:
            approved_email = None

        if approved_email is None:
            error_message = "The teacher email list is unavailable. Check the database connection and try again."
        elif not approved_email:
            error_message = "This email is not approved for teacher access. Contact the project owner."
        elif not name or len(name) > 150:
            error_message = "Enter your name (up to 150 characters)."
        elif password != confirm_password:
            error_message = "The passwords do not match."
        elif User.objects.filter(username=email).exists():
            error_message = "An account already exists for this email. Please sign in."
        else:
            candidate_user = User(username=email, email=email, first_name=name)
            try:
                validate_password(password, user=candidate_user)
                with transaction.atomic():
                    candidate_user.is_staff = True
                    candidate_user.set_password(password)
                    candidate_user.save()
                    TeacherAccount.objects.create(user=candidate_user)
                auth_login(request, candidate_user, backend="django.contrib.auth.backends.ModelBackend")
                return redirect("teacher-dashboard")
            except ValidationError as exc:
                error_message = " ".join(exc.messages)
            except IntegrityError:
                error_message = "An account already exists for this email. Please sign in."
    return render(request, "teacher_signup.html", {
        "error_message": error_message,
        "motivational_quote": motivational_quote(),
        "values": values,
    })


@require_http_methods(["GET", "POST"])
def teacher_login(request):
    error_message = None
    if request.method == "POST":
        email = request.POST.get("email", "").strip().casefold()
        password = request.POST.get("password", "")
        try:
            approved_email = TeacherEmail.objects.filter(email__iexact=email).exists()
        except DatabaseError:
            approved_email = None
        if approved_email is None:
            error_message = "The teacher email list is unavailable. Check the database connection and try again."
        else:
            user = authenticate(request, username=email, password=password) if approved_email else None
            if user:
                try:
                    user.teacher_account
                    auth_login(request, user)
                    return redirect("teacher-dashboard")
                except TeacherAccount.DoesNotExist:
                    pass
            error_message = "Email or password is incorrect, or this email is not approved for teacher access."
    return render(request, "teacher_login.html", {"error_message": error_message, "motivational_quote": motivational_quote()})


@login_required(login_url="teacher-login")
@require_http_methods(["GET", "POST"])
def teacher_dashboard(request):
    try:
        request.user.teacher_account
    except TeacherAccount.DoesNotExist:
        return redirect("teacher-login")
    if request.method == "POST":
        if request.POST.get("action") != "create_announcement":
            messages.error(request, "Choose a valid announcement action.")
            return redirect(f"{reverse('teacher-dashboard')}?section=announcements")

        category = request.POST.get("category", "").strip()
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        event_date_value = request.POST.get("event_date", "").strip()
        upload = request.FILES.get("attachment")
        allowed_categories = {value for value, _label in Announcement.CATEGORY_CHOICES}

        if category not in allowed_categories:
            messages.error(request, "Choose an announcement category.")
        elif not title or len(title) > 150:
            messages.error(request, "Enter a title up to 150 characters long.")
        elif not description:
            messages.error(request, "Enter announcement details before publishing.")
        elif upload and upload.size > MAX_ANNOUNCEMENT_ATTACHMENT_BYTES:
            messages.error(request, "The attachment must be 10 MB or smaller.")
        elif upload and upload.name.rsplit(".", 1)[-1].casefold() not in ANNOUNCEMENT_ATTACHMENT_EXTENSIONS:
            messages.error(request, "Attach a PDF, image, Word, PowerPoint, or Excel file.")
        else:
            try:
                posted_event_date = date.fromisoformat(event_date_value) if event_date_value else None
            except ValueError:
                posted_event_date = False
            if posted_event_date is False:
                messages.error(request, "Enter a valid event date.")
            else:
                Announcement.objects.create(
                    category=category,
                    title=title,
                    description=description,
                    event_date=posted_event_date,
                    attachment=upload,
                )
                messages.success(request, "Announcement published for students.")
        return redirect(f"{reverse('teacher-dashboard')}?section=announcements")

    sections = {"overview", "students", "announcements", "complaints", "feedback"}
    section = request.GET.get("section", "overview")
    if section not in sections:
        section = "overview"

    search_query = request.GET.get("q", "").strip()
    student_results = Student.objects.none()
    announcements = Announcement.objects.none()
    complaints = Complaint.objects.none()
    feedback_items = FacultyFeedback.objects.none()

    if section == "students":
        student_results = Student.objects.order_by("roll_no")
        if search_query:
            match = Q(name__icontains=search_query)
            if search_query.isdecimal():
                match |= Q(roll_no=int(search_query))
            student_results = student_results.filter(match)
    elif section == "announcements":
        announcements = Announcement.objects.all()
    elif section == "complaints":
        complaints = Complaint.objects.select_related("student").all()
    elif section == "feedback":
        feedback_items = FacultyFeedback.objects.select_related("student").all()

    return render(request, "teacher_dashboard.html", {
        "student_count": Student.objects.count(),
        "announcement_count": Announcement.objects.count(),
        "complaint_count": Complaint.objects.count(),
        "feedback_count": FacultyFeedback.objects.count(),
        "motivational_quote": teacher_motivational_quote(),
        "active_section": section,
        "search_query": search_query,
        "student_results": student_results,
        "announcements": announcements,
        "announcement_categories": Announcement.CATEGORY_CHOICES,
        "complaints": complaints,
        "feedback_items": feedback_items,
    })


@login_required(login_url="teacher-login")
@require_http_methods(["GET", "POST"])
def teacher_student_detail(request, pk):
    try:
        request.user.teacher_account
    except TeacherAccount.DoesNotExist:
        return redirect("teacher-login")

    student = get_object_or_404(Student, pk=pk)
    if request.method == "POST":
        action = request.POST.get("action", "")
        anchor = "profile"
        try:
            if action == "update_student":
                read_student_fields(request.POST, student)
                student.save()
                messages.success(request, "Student details updated.")
            elif action == "delete_student":
                if request.POST.get("confirm_delete") != "yes":
                    raise ValueError("Confirm the deletion before removing this student.")
                student.delete()
                messages.success(request, "Student and their related records were deleted.")
                return redirect(f"{reverse('teacher-dashboard')}?section=students")
            elif action in {"save_mark", "save_assessment"}:
                is_assessment = action == "save_assessment"
                anchor = "marks"
                record_id = request.POST.get("record_id", "").strip()
                data = request.POST.dict()
                data["student_id"] = student.pk
                if is_assessment:
                    record = None
                    if record_id:
                        record = get_object_or_404(AssessmentMark, pk=record_id, student=student)
                    record = read_assessment_mark(data, record)
                else:
                    record = None
                    if record_id:
                        record = get_object_or_404(Mark, pk=record_id, student=student)
                    record = read_mark(data, record)
                record.save()
                messages.success(request, "Assessment mark saved." if is_assessment else "Mark saved.")
            elif action in {"delete_mark", "delete_assessment"}:
                anchor = "marks"
                record_id = request.POST.get("record_id", "").strip()
                if action == "delete_assessment":
                    get_object_or_404(AssessmentMark, pk=record_id, student=student).delete()
                else:
                    get_object_or_404(Mark, pk=record_id, student=student).delete()
                messages.success(request, "Mark deleted.")
            elif action in {"save_attendance", "delete_attendance"}:
                anchor = "attendance"
                record_id = request.POST.get("record_id", "").strip()
                if action == "delete_attendance":
                    get_object_or_404(Attendance, pk=record_id, student=student).delete()
                    messages.success(request, "Attendance record deleted.")
                else:
                    status = request.POST.get("present", "")
                    if status not in {"present", "absent"}:
                        raise ValueError("Choose Present or Absent for the attendance status.")
                    attendance = None
                    if record_id:
                        attendance = get_object_or_404(Attendance, pk=record_id, student=student)
                    attendance = read_attendance({
                        "student_id": student.pk,
                        "date": request.POST.get("date", ""),
                        "present": status == "present",
                    }, attendance)
                    attendance.save()
                    messages.success(request, "Attendance record saved.")
            else:
                raise ValueError("Choose a valid student record action.")
        except ValueError as exc:
            messages.error(request, str(exc))
        except IntegrityError:
            messages.error(request, "That record conflicts with an existing student record.")
        return redirect(f"{reverse('teacher-student-detail', kwargs={'pk': student.pk})}#{anchor}")

    attendance_records = list(Attendance.objects.filter(student=student).order_by("-date", "-id"))
    present_count = sum(1 for item in attendance_records if item.present)
    attendance_percentage = round(present_count * 100 / len(attendance_records), 1) if attendance_records else 0
    if attendance_percentage >= 90:
        attendance_color, attendance_level = "#15966a", "Excellent"
    elif attendance_percentage > 75:
        attendance_color, attendance_level = "#d39a12", "Safe"
    else:
        attendance_color, attendance_level = "#ed8a2f", "Needs attention"

    monthly_totals = {}
    for record in attendance_records:
        month_key = record.date.strftime("%Y-%m")
        month = monthly_totals.setdefault(month_key, {"present": 0, "total": 0})
        month["total"] += 1
        month["present"] += int(record.present)
    monthly_attendance = []
    for month_key, month in sorted(monthly_totals.items()):
        month_date = date.fromisoformat(f"{month_key}-01")
        monthly_attendance.append({
            "label": month_date.strftime("%b %Y"),
            "present": month["present"],
            "total": month["total"],
            "percentage": round(month["present"] * 100 / month["total"], 1),
        })

    return render(request, "teacher_student_detail.html", {
        "student": student,
        "subjects": Subject.objects.order_by("name"),
        "assessment_marks": AssessmentMark.objects.filter(student=student).select_related("subject").order_by(
            "academic_year", "semester", "exam_type", "subject__name"
        ),
        "attendance_records": attendance_records,
        "present_count": present_count,
        "absent_count": len(attendance_records) - present_count,
        "attendance_total": len(attendance_records),
        "attendance_percentage": attendance_percentage,
        "attendance_color": attendance_color,
        "attendance_level": attendance_level,
        "monthly_attendance": monthly_attendance,
        "year_choices": AssessmentMark.YEAR_CHOICES,
        "semester_choices": AssessmentMark.SEMESTER_CHOICES,
        "exam_type_choices": AssessmentMark.EXAM_TYPE_CHOICES,
        "today": date.today().isoformat(),
    })


@require_http_methods(["GET", "POST"])
def register_student(request):
    if request.user.is_authenticated:
        account = user_student_account(request.user)
        if account:
            return redirect("student-page", pk=account.student_id)
    if request.method == "GET":
        return registration_response(request)

    try:
        admission_mode = request.POST.get("admission_mode", "").strip().casefold()
        fee_defaults = {"management": ("Management", "150000.00"), "regular": ("Regular", "56000.00")}
        if admission_mode not in fee_defaults:
            raise ValueError("Choose either Management or Regular as the admission mode")
        saved_mode, total_fee = fee_defaults[admission_mode]
        data = {field: request.POST.get(field, "") for field in ("roll_no", "name", "fee_paid")}
        data["admission_mode"] = saved_mode
        # Derive the standard fee on the server so a modified browser value cannot change it.
        data["total_fee"] = total_fee
        student = read_student_fields(data)
        roll_no = int(student.roll_no)
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")
        if password != confirm_password:
            raise ValueError("The passwords do not match.")
        candidate_user = User(username=str(roll_no), first_name=student.name)
        try:
            validate_password(password, user=candidate_user)
        except ValidationError as exc:
            raise ValueError(" ".join(exc.messages)) from exc

        existing_student = Student.objects.filter(roll_no=roll_no).first()
        if existing_student:
            if existing_student.name.strip().casefold() != student.name.strip().casefold():
                raise ValueError("That roll number is already registered with different student details.")
            if StudentAccount.objects.filter(student=existing_student).exists():
                raise ValueError("An account already exists for this roll number. Please sign in instead.")
            student = existing_student

        with transaction.atomic():
            if not existing_student:
                student.roll_no = roll_no
                student.save(force_insert=True)
            else:
                student.admission_mode = saved_mode
                student.total_fee = Decimal(total_fee)
                student.save(update_fields=("admission_mode", "total_fee"))
            user = User.objects.create_user(
                username=str(roll_no),
                first_name=student.name[:150],
                password=password,
            )
            StudentAccount.objects.create(user=user, student=student)

        auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("student-page", pk=student.id)
    except ValueError as exc:
        return registration_response(request, str(exc), status=400)
    except IntegrityError:
        return registration_response(request, "This roll number already has an account. Please sign in.", status=409)


@require_http_methods(["GET", "POST"])
def student_login(request):
    if request.user.is_authenticated:
        try:
            account = request.user.student_account
            return redirect("student-page", pk=account.student_id)
        except StudentAccount.DoesNotExist:
            pass

    error_message = None
    if request.method == "POST":
        raw_roll_no = request.POST.get("roll_no", "").strip()
        password = request.POST.get("password", "")
        try:
            if not raw_roll_no.isdigit():
                raise ValueError
            user = authenticate(request, username=str(int(raw_roll_no)), password=password)
        except ValueError:
            user = None
        if user is not None:
            try:
                account = user.student_account
            except StudentAccount.DoesNotExist:
                account = None
            if account:
                auth_login(request, user)
                next_url = request.GET.get("next", "")
                if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                    return redirect(next_url)
                return redirect("student-page", pk=account.student_id)
        error_message = "Roll number or password is incorrect. Please try again."

    return render(request, "login.html", {"error_message": error_message, "motivational_quote": motivational_quote()}, status=400 if error_message else 200)


@require_http_methods(["POST"])
def student_logout(request):
    auth_logout(request)
    return redirect("home")


@login_required
@require_http_methods(["GET", "POST"])
def student_profile(request):
    account = user_student_account(request.user)
    if account is None:
        return redirect("home")

    error_message = None
    if request.method == "POST":
        current_password = request.POST.get("current_password", "")
        new_password = request.POST.get("new_password", "")
        confirm_password = request.POST.get("confirm_password", "")
        if not request.user.check_password(current_password):
            error_message = "Your current password is incorrect."
        elif new_password != confirm_password:
            error_message = "The new passwords do not match."
        else:
            try:
                validate_password(new_password, user=request.user)
                request.user.set_password(new_password)
                request.user.save(update_fields=["password"])
                update_session_auth_hash(request, request.user)
                messages.success(request, "Your password was changed successfully.")
                return redirect("student-profile")
            except ValidationError as exc:
                error_message = " ".join(exc.messages)

    return render(request, "student_profile.html", {
        "student": account.student,
        "error_message": error_message,
    })


def user_student_account(user):
    try:
        return user.student_account
    except (AttributeError, StudentAccount.DoesNotExist):
        return None


@login_required(login_url="login")
@require_http_methods(["POST"])
def mark_announcements_read(request):
    account = user_student_account(request.user)
    if account is None:
        return JsonResponse({"ok": False}, status=403)
    StudentAccount.objects.filter(pk=account.pk).update(announcements_read_at=timezone.now())
    return JsonResponse({"ok": True})


def api_access_error(request, student_id=None, staff_only=False):
    if not request.user.is_authenticated:
        return error("Please sign in to access this resource.", 401)
    if staff_only:
        return None if request.user.is_staff else error("Only staff can make this change.", 403)
    if student_id is None or request.user.is_staff:
        return None
    account = user_student_account(request.user)
    if account is None or account.student_id != student_id:
        return error("You do not have access to this student's information.", 403)
    return None


def student_page(request, pk):
    if not request.user.is_authenticated:
        return redirect(f"{reverse('login')}?next={request.path}")
    account = user_student_account(request.user)
    if not request.user.is_staff and (account is None or account.student_id != pk):
        return render(request, "student_not_found.html", status=404)
    try:
        student = Student.objects.get(pk=pk)
    except Student.DoesNotExist:
        return render(request, "student_not_found.html", status=404)
    details = student_json(student, include_records=True)
    for mark in details["marks"]:
        percentage = round(mark["marks"] * 100 / mark["max_marks"]) if mark["max_marks"] else 0
        mark["percentage"] = max(0, min(100, percentage))
    assessment_records = list(
        AssessmentMark.objects.filter(student=student)
        .select_related("subject")
        .order_by("academic_year", "semester", "subject__name", "exam_type")
    )
    grouped_assessments = {}
    assessment_percentages = []
    exam_labels = {"MID1": "Mid 1", "MID2": "Mid 2", "SEMESTER": "Semester Exam"}
    for record in assessment_records:
        percentage = round(record.marks * 100 / record.max_marks, 1) if record.max_marks else 0
        assessment_percentages.append(percentage)
        category = grouped_assessments.setdefault((record.academic_year, record.semester, record.exam_type), [])
        category.append({
            "subject": record.subject.name,
            "marks": record.marks,
            "max_marks": record.max_marks,
            "percentage": percentage,
        })
    year_sections = []
    for year_number, year_label in AssessmentMark.YEAR_CHOICES:
        semesters = []
        for semester_number, semester_label in AssessmentMark.SEMESTER_CHOICES:
            assessments = []
            for exam_code, exam_label in AssessmentMark.EXAM_TYPE_CHOICES:
                assessments.append({
                    "code": exam_code,
                    "label": exam_label,
                    "marks": grouped_assessments.get((year_number, semester_number, exam_code), []),
                })
            semesters.append({"number": semester_number, "label": semester_label, "assessments": assessments})
        year_sections.append({"number": year_number, "label": year_label, "semesters": semesters})

    marks = details["marks"]
    attendance = details["attendance"]
    marks_average = round(sum(assessment_percentages) / len(assessment_percentages)) if assessment_percentages else None
    present_count = sum(1 for entry in attendance if entry["present"])
    attendance_rate = round(present_count * 100 / len(attendance), 1) if attendance else 0
    if attendance_rate >= 90:
        attendance_color, attendance_level = "#15966a", "Excellent"
    elif attendance_rate > 75:
        attendance_color, attendance_level = "#d39a12", "Safe"
    else:
        attendance_color, attendance_level = "#ed8a2f", "Needs attention"

    monthly_totals = {}
    for entry in attendance:
        month_key = entry["date"][:7]
        month_data = monthly_totals.setdefault(month_key, {"present": 0, "total": 0})
        month_data["total"] += 1
        month_data["present"] += int(entry["present"])
    monthly_attendance = []
    for month_key, month_data in sorted(monthly_totals.items()):
        month_date = date.fromisoformat(f"{month_key}-01")
        monthly_attendance.append({
            "label": month_date.strftime("%b %Y"),
            "present": month_data["present"],
            "total": month_data["total"],
            "percentage": round(month_data["present"] * 100 / month_data["total"], 1),
        })
    attendance_page = Paginator(attendance, 5).get_page(request.GET.get("attendance_page", 1))
    announcements = Announcement.objects.order_by("-posted_on", "-id")
    has_unread_announcements = announcements.filter(posted_on__gt=account.announcements_read_at).exists() if account and account.announcements_read_at else bool(announcements.exists())
    upcoming_exam = Announcement.objects.filter(
        category="exam_update",
        event_date__gte=date.today(),
    ).order_by("event_date", "posted_on").first()
    exam_title = upcoming_exam.title if upcoming_exam else "Semester exam"
    exam_date = upcoming_exam.event_date if upcoming_exam else DEFAULT_SEMESTER_EXAM_DATE
    if exam_date < date.today():
        exam_date = None
    timetable = Announcement.objects.filter(category="timetable").order_by("-posted_on", "-id").first()
    next_period = next_period_from_timetable(timetable)
    exam_days_remaining = (exam_date - date.today()).days if exam_date else None
    return render(request, "student_detail.html", {
        "student": details,
        "year_sections": year_sections,
        "assessment_mark_count": len(assessment_records),
        "marks_average": marks_average,
        "present_count": present_count,
        "attendance_rate": attendance_rate,
        "days_to_75": max(0, 3 * len(attendance) - 4 * present_count),
        "days_to_90": max(0, 9 * len(attendance) - 10 * present_count),
        "absent_count": len(attendance) - present_count,
        "attendance_color": attendance_color,
        "attendance_level": attendance_level,
        "monthly_attendance": monthly_attendance,
        "attendance_page": attendance_page,
        "announcements": announcements,
        "has_unread_announcements": has_unread_announcements,
        "upcoming_exam": upcoming_exam,
        "exam_title": exam_title,
        "exam_date": exam_date,
        "exam_days_remaining": exam_days_remaining,
        "next_period": next_period,
        "announcement_categories": Announcement.CATEGORY_CHOICES,
        "faculty_subjects": FACULTY_SUBJECTS,
        "fee_balance": Decimal(details["total_fee"]) - Decimal(details["fee_paid"]),
        "fee_paid_percentage": min(100, round(Decimal(details["fee_paid"]) * 100 / Decimal(details["total_fee"]))) if Decimal(details["total_fee"]) > 0 else 0,
        "motivational_quote": motivational_quote(),
    })


@login_required(login_url="login")
@require_http_methods(["GET"])
def student_next_period(request):
    account = user_student_account(request.user)
    if account is None:
        return JsonResponse({"available": False}, status=403)
    timetable = Announcement.objects.filter(category="timetable").order_by("-posted_on", "-id").first()
    period = next_period_from_timetable(timetable)
    if period is None:
        return JsonResponse({"available": False})
    return JsonResponse({"available": True, **period})


@login_required(login_url="login")
@require_http_methods(["POST"])
def submit_complaint(request):
    account = user_student_account(request.user)
    if account is None:
        return error("A student account is required to submit a complaint.", 403)
    content = request.POST.get("content", "").strip()
    if len(content) < 5:
        messages.error(request, "Please write at least 5 characters in your complaint.")
        return redirect(f"{reverse('student-page', kwargs={'pk': account.student_id})}#panel-complaints")
    if len(content) > 150:
        messages.error(request, "The complaint must be 150 characters or fewer.")
        return redirect(f"{reverse('student-page', kwargs={'pk': account.student_id})}#panel-complaints")

    complaint = Complaint.objects.create(student=account.student, content=content)
    email_sent = False
    if settings.TEACHER_EMAIL and settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD:
        subject = f"Student complaint from {account.student.name} (roll {account.student.roll_no})"
        body_text = (
            f"Student: {account.student.name}\n"
            f"Roll number: {account.student.roll_no}\n"
            f"Submitted: {complaint.submitted_at:%Y-%m-%d %H:%M}\n\n"
            f"Complaint:\n{content}"
        )
        try:
            email_sent = send_mail(
                subject,
                body_text,
                settings.DEFAULT_FROM_EMAIL,
                [settings.TEACHER_EMAIL],
                fail_silently=False,
            ) == 1
        except Exception:
            logging.getLogger(__name__).exception("Complaint email delivery failed for complaint_id=%s", complaint.pk)

    complaint.email_sent = email_sent
    complaint.save(update_fields=("email_sent",))
    if email_sent:
        messages.success(request, "Your complaint was submitted and emailed to the teacher.")
    else:
        messages.warning(request, "Your complaint was saved, but email delivery is not configured or could not be confirmed.")
    return redirect(f"{reverse('student-page', kwargs={'pk': account.student_id})}#panel-complaints")


@login_required(login_url="login")
@require_http_methods(["POST"])
def submit_feedback(request):
    account = user_student_account(request.user)
    if account is None:
        return error("A student account is required to submit faculty feedback.", 403)
    submitted_faculty = request.POST.get("faculty_name", "").strip()
    faculty_lookup = {name.casefold(): name for name in FACULTY_SUBJECTS}
    faculty_name = faculty_lookup.get(submitted_faculty.casefold(), "")
    comments = request.POST.get("comments", "").strip()
    try:
        rating = int(request.POST.get("rating", ""))
    except ValueError:
        rating = 0
    if not faculty_name:
        messages.error(request, "Choose a faculty subject from the list.")
    elif rating not in {1, 2, 3, 4, 5}:
        messages.error(request, "Choose a rating from 1 to 5 stars.")
    elif len(comments) > 2000:
        messages.error(request, "Feedback comments must be 2,000 characters or fewer.")
    else:
        FacultyFeedback.objects.create(
            student=account.student,
            faculty_name=faculty_name,
            rating=rating,
            comments=comments,
        )
        messages.success(request, "Thank you. Your faculty feedback has been submitted.")
    return redirect(f"{reverse('student-page', kwargs={'pk': account.student_id})}#panel-feedback")


def body(request):
    try:
        data = json.loads(request.body or b"{}")
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Request body must be a valid JSON object") from exc


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def student_json(s, include_records=False):
    data = {"id": s.id, "roll_no": s.roll_no, "name": s.name,
            "admission_mode": s.admission_mode, "total_fee": str(s.total_fee), "fee_paid": str(s.fee_paid)}
    if include_records:
        data["marks"] = [{"id": m.id, "subject_id": m.subject_id, "subject": m.subject.name,
                          "marks": m.marks, "max_marks": m.max_marks}
                         for m in s.mark_set.select_related("subject").order_by("subject__name")]
        data["attendance"] = [{"id": a.id, "date": a.date.isoformat(), "present": a.present}
                              for a in s.attendance_set.order_by("-date")]
    return data


def read_student_fields(data, instance=None):
    fields = ("roll_no", "name", "admission_mode", "total_fee", "fee_paid")
    values = {}
    for key in fields:
        if key in data:
            values[key] = data[key]
        elif instance is None:
            raise ValueError(f"Missing required field: {key}")
    s = instance or Student()
    for key, value in values.items():
        setattr(s, key, value)
    roll_text = str(s.roll_no).strip()
    unchanged_legacy_roll = instance is not None and roll_text == str(instance.roll_no)
    if not unchanged_legacy_roll and not re.fullmatch(r"267\d{7}", roll_text):
        raise ValueError("Roll number must contain exactly 10 digits and start with 267")
    s.roll_no = int(roll_text)
    if not s.name or len(s.name) > 100:
        raise ValueError("name is required and must be at most 100 characters")
    admission_mode = str(s.admission_mode).strip().casefold()
    admission_modes = {"management": "Management", "regular": "Regular"}
    if admission_mode not in admission_modes:
        raise ValueError("Choose either Management or Regular as the admission mode")
    s.admission_mode = admission_modes[admission_mode]
    for key in ("total_fee", "fee_paid"):
        try:
            amount = Decimal(str(getattr(s, key)))
        except (InvalidOperation, TypeError):
            raise ValueError(f"{key} must be a valid decimal amount")
        if amount < 0 or amount > Decimal("99999999.99"):
            raise ValueError(f"{key} must be between 0 and 99999999.99")
        setattr(s, key, amount)
    return s


def related_ids(data, required=True):
    student_id, subject_id = data.get("student_id"), data.get("subject_id")
    if required and (student_id is None or subject_id is None):
        raise ValueError("student_id and subject_id are required")
    try:
        student = Student.objects.get(pk=int(student_id)) if student_id is not None else None
        subject = Subject.objects.get(pk=int(subject_id)) if subject_id is not None else None
    except (Student.DoesNotExist, Subject.DoesNotExist, TypeError, ValueError):
        raise ValueError("student_id or subject_id does not identify an existing record")
    return student, subject


@require_http_methods(["GET", "POST"])
def students_collection(request):
    if request.method == "GET":
        access_error = api_access_error(request)
        if access_error:
            return access_error
        if request.user.is_staff:
            students = Student.objects.order_by("roll_no")
        else:
            account = user_student_account(request.user)
            students = Student.objects.filter(pk=account.student_id).order_by("roll_no") if account else Student.objects.none()
        roll_no = request.GET.get("roll_no")
        if roll_no:
            try:
                students = students.filter(roll_no=int(roll_no))
            except ValueError:
                return error("roll_no must be an integer")
        return JsonResponse([student_json(s) for s in students], safe=False)
    access_error = api_access_error(request, staff_only=True)
    if access_error:
        return access_error
    try:
        s = read_student_fields(body(request))
        s.save(force_insert=True)
        return JsonResponse(student_json(s), status=201)
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("That roll_no is already in use.", 409)


@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def student_detail(request, pk):
    access_error = api_access_error(request, student_id=pk, staff_only=request.method != "GET")
    if access_error:
        return access_error
    try:
        s = Student.objects.get(pk=pk)
    except Student.DoesNotExist:
        return error("Student not found", 404)
    if request.method == "GET":
        return JsonResponse(student_json(s, include_records=True))
    if request.method == "DELETE":
        s.delete()
        return JsonResponse({"deleted": True})
    try:
        data = body(request)
        if request.method == "PUT":
            replacement = read_student_fields(data)
            for field in ("roll_no", "name", "admission_mode", "total_fee", "fee_paid"):
                setattr(s, field, getattr(replacement, field))
        else:
            read_student_fields(data, s)
        s.save()
        return JsonResponse(student_json(s))
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("That roll_no is already in use.", 409)


def subject_json(s):
    return {"id": s.id, "name": s.name}


@require_http_methods(["GET", "POST"])
def subjects_collection(request):
    if request.method == "GET":
        access_error = api_access_error(request)
        if access_error:
            return access_error
        return JsonResponse([subject_json(s) for s in Subject.objects.order_by("name")], safe=False)
    access_error = api_access_error(request, staff_only=True)
    if access_error:
        return access_error
    try:
        data = body(request)
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 100:
            return error("name is required and must be at most 100 characters")
        s = Subject(name=name)
        s.save(force_insert=True)
        return JsonResponse(subject_json(s), status=201)
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("A subject with that name already exists.", 409)


@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def subject_detail(request, pk):
    access_error = api_access_error(request, staff_only=request.method != "GET")
    if access_error:
        return access_error
    try:
        s = Subject.objects.get(pk=pk)
    except Subject.DoesNotExist:
        return error("Subject not found", 404)
    if request.method == "GET":
        return JsonResponse(subject_json(s))
    if request.method == "DELETE":
        s.delete()
        return JsonResponse({"deleted": True})
    try:
        data = body(request)
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 100:
            return error("name is required and must be at most 100 characters")
        s.name = name
        s.save()
        return JsonResponse(subject_json(s))
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("A subject with that name already exists.", 409)


def mark_json(m):
    return {"id": m.id, "student_id": m.student_id, "subject_id": m.subject_id,
            "student": m.student.name, "subject": m.subject.name, "marks": m.marks, "max_marks": m.max_marks}


def read_mark(data, instance=None):
    m = instance or Mark()
    student, subject = related_ids(data, required=instance is None)
    if student is not None: m.student = student
    if subject is not None: m.subject = subject
    for key in ("marks", "max_marks"):
        if key in data: setattr(m, key, data[key])
        elif instance is None and key == "marks": raise ValueError("marks is required")
    try:
        m.marks, m.max_marks = int(m.marks), int(m.max_marks)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("marks and max_marks must be integers")
    if not 0 <= m.marks <= 32767 or not 0 <= m.max_marks <= 32767:
        raise ValueError("marks and max_marks must be between 0 and 32767")
    return m


@require_http_methods(["GET", "POST"])
def marks_collection(request):
    if request.method == "GET":
        access_error = api_access_error(request)
        if access_error:
            return access_error
        qs = Mark.objects.select_related("student", "subject").order_by("student__roll_no", "subject__name")
        if request.user.is_staff:
            if request.GET.get("student_id"): qs = qs.filter(student_id=request.GET["student_id"])
        else:
            account = user_student_account(request.user)
            qs = qs.filter(student_id=account.student_id) if account else qs.none()
        return JsonResponse([mark_json(m) for m in qs], safe=False)
    access_error = api_access_error(request, staff_only=True)
    if access_error:
        return access_error
    try:
        m = read_mark(body(request)); m.save(force_insert=True)
        return JsonResponse(mark_json(m), status=201)
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("This student already has a mark for that subject.", 409)


@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def mark_detail(request, pk):
    access_error = api_access_error(request, staff_only=request.method != "GET")
    if access_error:
        return access_error
    try: m = Mark.objects.select_related("student", "subject").get(pk=pk)
    except Mark.DoesNotExist: return error("Mark not found", 404)
    access_error = api_access_error(request, student_id=m.student_id, staff_only=request.method != "GET")
    if access_error:
        return access_error
    if request.method == "GET": return JsonResponse(mark_json(m))
    if request.method == "DELETE":
        m.delete(); return JsonResponse({"deleted": True})
    try:
        data = body(request)
        if request.method == "PUT":
            replacement = read_mark(data)
            m.student, m.subject, m.marks, m.max_marks = replacement.student, replacement.subject, replacement.marks, replacement.max_marks
        else: read_mark(data, m)
        m.save(); m = Mark.objects.select_related("student", "subject").get(pk=pk)
        return JsonResponse(mark_json(m))
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("This student already has a mark for that subject.", 409)


def assessment_mark_json(record):
    return {
        "id": record.id,
        "student_id": record.student_id,
        "subject_id": record.subject_id,
        "subject": record.subject.name,
        "academic_year": record.academic_year,
        "semester": record.semester,
        "exam_type": record.exam_type,
        "marks": record.marks,
        "max_marks": record.max_marks,
    }


def read_assessment_mark(data, instance=None):
    record = instance or AssessmentMark()
    student, subject = related_ids(data, required=instance is None)
    if student is not None:
        record.student = student
    if subject is not None:
        record.subject = subject
    for field in ("academic_year", "semester", "exam_type", "marks", "max_marks"):
        if field in data:
            setattr(record, field, data[field])
        elif instance is None and field not in {"max_marks"}:
            raise ValueError(f"{field} is required")
    try:
        record.academic_year = int(record.academic_year)
        record.semester = int(record.semester)
        record.marks = int(record.marks)
        record.max_marks = int(record.max_marks)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Year, semester, marks, and maximum marks must be valid numbers")
    record.exam_type = str(record.exam_type).upper()
    if record.academic_year not in {1, 2, 3, 4}:
        raise ValueError("academic_year must be between 1 and 4")
    if record.semester not in {1, 2}:
        raise ValueError("semester must be 1 or 2")
    if record.exam_type not in {"MID1", "MID2", "SEMESTER"}:
        raise ValueError("exam_type must be MID1, MID2, or SEMESTER")
    record.max_marks = 100 if record.exam_type == "SEMESTER" else 30
    if not 0 <= record.marks <= record.max_marks:
        raise ValueError("Mid 1 and Mid 2 marks must be 0–30; Semester Exam marks must be 0–100.")
    return record


@require_http_methods(["GET", "POST"])
def assessment_marks_collection(request):
    if request.method == "GET":
        access_error = api_access_error(request)
        if access_error:
            return access_error
        records = AssessmentMark.objects.select_related("student", "subject").order_by(
            "academic_year", "semester", "subject__name", "exam_type"
        )
        if request.user.is_staff:
            if request.GET.get("student_id"):
                records = records.filter(student_id=request.GET["student_id"])
        else:
            account = user_student_account(request.user)
            records = records.filter(student_id=account.student_id) if account else records.none()
        if request.GET.get("academic_year"):
            records = records.filter(academic_year=request.GET["academic_year"])
        if request.GET.get("semester"):
            records = records.filter(semester=request.GET["semester"])
        if request.GET.get("exam_type"):
            records = records.filter(exam_type=request.GET["exam_type"].upper())
        return JsonResponse([assessment_mark_json(record) for record in records], safe=False)

    access_error = api_access_error(request, staff_only=True)
    if access_error:
        return access_error
    try:
        record = read_assessment_mark(body(request))
        record.save(force_insert=True)
        return JsonResponse(assessment_mark_json(record), status=201)
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("A score already exists for this subject, year, semester, and exam.", 409)


@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def assessment_mark_detail(request, pk):
    access_error = api_access_error(request, staff_only=request.method != "GET")
    if access_error:
        return access_error
    try:
        record = AssessmentMark.objects.select_related("student", "subject").get(pk=pk)
    except AssessmentMark.DoesNotExist:
        return error("Assessment mark not found", 404)
    access_error = api_access_error(request, student_id=record.student_id, staff_only=request.method != "GET")
    if access_error:
        return access_error
    if request.method == "GET":
        return JsonResponse(assessment_mark_json(record))
    if request.method == "DELETE":
        record.delete()
        return JsonResponse({"deleted": True})
    try:
        data = body(request)
        if request.method == "PUT":
            replacement = read_assessment_mark(data)
            record.student, record.subject = replacement.student, replacement.subject
            for field in ("academic_year", "semester", "exam_type", "marks", "max_marks"):
                setattr(record, field, getattr(replacement, field))
        else:
            read_assessment_mark(data, record)
        record.save()
        record = AssessmentMark.objects.select_related("student", "subject").get(pk=pk)
        return JsonResponse(assessment_mark_json(record))
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("A score already exists for this subject, year, semester, and exam.", 409)


def attendance_json(a):
    return {"id": a.id, "student_id": a.student_id, "student": a.student.name,
            "date": a.date.isoformat(), "present": a.present}


def read_attendance(data, instance=None):
    a = instance or Attendance()
    if "student_id" in data:
        try: a.student = Student.objects.get(pk=int(data["student_id"]))
        except (Student.DoesNotExist, TypeError, ValueError): raise ValueError("student_id does not identify an existing student")
    elif instance is None: raise ValueError("student_id is required")
    if "date" in data:
        try: a.date = date.fromisoformat(str(data["date"]))
        except ValueError: raise ValueError("date must use YYYY-MM-DD format")
    elif instance is None: raise ValueError("date is required")
    if "present" in data:
        if not isinstance(data["present"], bool): raise ValueError("present must be true or false")
        a.present = data["present"]
    elif instance is None: a.present = True
    return a


@require_http_methods(["GET", "POST"])
def attendance_collection(request):
    if request.method == "GET":
        access_error = api_access_error(request)
        if access_error:
            return access_error
        qs = Attendance.objects.select_related("student").order_by("-date", "student__roll_no")
        if request.user.is_staff:
            if request.GET.get("student_id"): qs = qs.filter(student_id=request.GET["student_id"])
        else:
            account = user_student_account(request.user)
            qs = qs.filter(student_id=account.student_id) if account else qs.none()
        return JsonResponse([attendance_json(a) for a in qs], safe=False)
    access_error = api_access_error(request, staff_only=True)
    if access_error:
        return access_error
    try:
        a = read_attendance(body(request)); a.save(force_insert=True)
        return JsonResponse(attendance_json(a), status=201)
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("Attendance for this student and date already exists.", 409)


@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def attendance_detail(request, pk):
    access_error = api_access_error(request, staff_only=request.method != "GET")
    if access_error:
        return access_error
    try: a = Attendance.objects.select_related("student").get(pk=pk)
    except Attendance.DoesNotExist: return error("Attendance record not found", 404)
    access_error = api_access_error(request, student_id=a.student_id, staff_only=request.method != "GET")
    if access_error:
        return access_error
    if request.method == "GET": return JsonResponse(attendance_json(a))
    if request.method == "DELETE":
        a.delete(); return JsonResponse({"deleted": True})
    try:
        data = body(request)
        if request.method == "PUT":
            replacement = read_attendance(data)
            a.student, a.date, a.present = replacement.student, replacement.date, replacement.present
        else:
            read_attendance(data, a)
        a.save(); a = Attendance.objects.select_related("student").get(pk=a.pk)
        return JsonResponse(attendance_json(a))
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("Attendance for this student and date already exists.", 409)
