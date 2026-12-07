import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from .models import AssessmentMark, Attendance, Mark, Student, StudentAccount, Subject


def registration_response(request, error_message=None, status=200):
    fields = ("roll_no", "name", "admission_mode", "total_fee", "fee_paid")
    values = {field: request.POST.get(field, "") for field in fields}
    return render(request, "index.html", {"values": values, "error_message": error_message}, status=status)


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

    return render(request, "login.html", {"error_message": error_message}, status=400 if error_message else 200)


@require_http_methods(["POST"])
def student_logout(request):
    auth_logout(request)
    return redirect("home")


def user_student_account(user):
    try:
        return user.student_account
    except (AttributeError, StudentAccount.DoesNotExist):
        return None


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
    return render(request, "student_detail.html", {
        "student": details,
        "year_sections": year_sections,
        "assessment_mark_count": len(assessment_records),
        "marks_average": marks_average,
        "present_count": present_count,
        "attendance_rate": attendance_rate,
        "absent_count": len(attendance) - present_count,
        "attendance_color": attendance_color,
        "attendance_level": attendance_level,
        "monthly_attendance": monthly_attendance,
        "attendance_page": attendance_page,
        "fee_balance": Decimal(details["total_fee"]) - Decimal(details["fee_paid"]),
    })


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
    try:
        s.roll_no = int(s.roll_no)
    except (TypeError, ValueError):
        raise ValueError("roll_no must be an integer")
    if not 0 <= s.roll_no <= 32767:
        raise ValueError("roll_no must be between 0 and 32767")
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
    if not 1 <= record.max_marks <= 32767 or not 0 <= record.marks <= record.max_marks:
        raise ValueError("marks must be between 0 and max_marks, with max_marks between 1 and 32767")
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
