import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import Attendance, Mark, Student, Subject


def home(request):
    return render(request, "index.html")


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
    if not 0 <= int(s.roll_no) <= 32767:
        raise ValueError("roll_no must be between 0 and 32767")
    if not s.name or len(s.name) > 100:
        raise ValueError("name is required and must be at most 100 characters")
    if not s.admission_mode or len(s.admission_mode) > 12:
        raise ValueError("admission_mode is required and must be at most 12 characters")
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


@csrf_exempt
@require_http_methods(["GET", "POST"])
def students_collection(request):
    if request.method == "GET":
        students = Student.objects.order_by("roll_no")
        roll_no = request.GET.get("roll_no")
        if roll_no:
            try:
                students = students.filter(roll_no=int(roll_no))
            except ValueError:
                return error("roll_no must be an integer")
        return JsonResponse([student_json(s) for s in students], safe=False)
    try:
        s = read_student_fields(body(request))
        s.save(force_insert=True)
        return JsonResponse(student_json(s), status=201)
    except ValueError as exc:
        return error(str(exc))
    except IntegrityError:
        return error("That roll_no is already in use.", 409)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def student_detail(request, pk):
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


@csrf_exempt
@require_http_methods(["GET", "POST"])
def subjects_collection(request):
    if request.method == "GET":
        return JsonResponse([subject_json(s) for s in Subject.objects.order_by("name")], safe=False)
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


@csrf_exempt
@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def subject_detail(request, pk):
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


@csrf_exempt
@require_http_methods(["GET", "POST"])
def marks_collection(request):
    if request.method == "GET":
        qs = Mark.objects.select_related("student", "subject").order_by("student__roll_no", "subject__name")
        if request.GET.get("student_id"): qs = qs.filter(student_id=request.GET["student_id"])
        return JsonResponse([mark_json(m) for m in qs], safe=False)
    try:
        m = read_mark(body(request)); m.save(force_insert=True)
        return JsonResponse(mark_json(m), status=201)
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("This student already has a mark for that subject.", 409)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def mark_detail(request, pk):
    try: m = Mark.objects.select_related("student", "subject").get(pk=pk)
    except Mark.DoesNotExist: return error("Mark not found", 404)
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


@csrf_exempt
@require_http_methods(["GET", "POST"])
def attendance_collection(request):
    if request.method == "GET":
        qs = Attendance.objects.select_related("student").order_by("-date", "student__roll_no")
        if request.GET.get("student_id"): qs = qs.filter(student_id=request.GET["student_id"])
        return JsonResponse([attendance_json(a) for a in qs], safe=False)
    try:
        a = read_attendance(body(request)); a.save(force_insert=True)
        return JsonResponse(attendance_json(a), status=201)
    except ValueError as exc: return error(str(exc))
    except IntegrityError: return error("Attendance for this student and date already exists.", 409)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "PUT", "DELETE"])
def attendance_detail(request, pk):
    try: a = Attendance.objects.select_related("student").get(pk=pk)
    except Attendance.DoesNotExist: return error("Attendance record not found", 404)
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
