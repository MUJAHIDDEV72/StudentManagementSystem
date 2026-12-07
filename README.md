# Student Management System

A small Django project for the existing PostgreSQL `public.student`, `public.subject`, `public.mark`, and `public.attendance` tables. Those models are unmanaged, so Django does not create or alter your four existing tables. Django migrations create the built-in authentication/session tables and a `student_account` table that links a hashed-password login to a student record.

Students register with a roll number and password, then sign in later using those same credentials. Passwords are stored as Django password hashes. After registration or sign-in, the student sees their own profile, marks, and attendance. Marks and attendance show an empty-state message until records have been added. A student can only view their own record; API writes require a staff account.

## Run locally (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DB_NAME = "postgres"
$env:DB_USER = "postgres"
$env:DB_PASSWORD = "your-postgres-password"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

Run `migrate` once before the first start, and again after pulling new migrations. It creates Django's login/session tables, `student_account`, and `student_assessment_mark`; it does not change the four existing student-management tables. Open <http://127.0.0.1:8000/> to sign in; use the create-account link to register. The admission mode sets the standard fee to 150000 for Management or 56000 for Regular. Set `DB_PASSWORD` in your shell to the password for your local database; credentials are not stored in the project. The database and user default to `postgres`, and host and port default to `localhost:5432`.

## API

All API endpoints require sign-in. Students can read only their own student, marks, and attendance records. Write operations require a staff account. Collection endpoints accept `GET` and `POST`; item endpoints accept `GET`, `PUT`, `PATCH`, and `DELETE`. `PUT` replaces editable fields; `PATCH` changes only supplied fields.

| Resource | Collection | Item |
|---|---|---|
| Students | `/api/students/` | `/api/students/{id}/` |
| Subjects | `/api/subjects/` | `/api/subjects/{id}/` |
| Marks | `/api/marks/` | `/api/marks/{id}/` |
| Year/semester assessment marks | `/api/assessment-marks/` | `/api/assessment-marks/{id}/` |
| Attendance | `/api/attendance/` | `/api/attendance/{id}/` |

Students see only their own assessment marks. Staff can create assessment marks with `student_id`, `subject_id`, `academic_year` (1–4), `semester` (1–2), `exam_type` (`MID1`, `MID2`, or `SEMESTER`), `marks`, and optional `max_marks`. The existing `mark` table has no year/semester/exam fields, so its records remain listed separately as unclassified legacy marks.

### Example payloads

```json
{"roll_no": 12, "name": "Asha Kumar", "admission_mode": "Regular", "total_fee": 25000, "fee_paid": 10000}
```

```json
{"name": "Mathematics"}
```

```json
{"student_id": 1, "subject_id": 1, "marks": 87, "max_marks": 100}
```

For a year/semester-specific assessment:

```json
{"student_id": 1, "subject_id": 1, "academic_year": 1, "semester": 1, "exam_type": "MID1", "marks": 87, "max_marks": 100}
```

```json
{"student_id": 1, "date": "2026-12-07", "present": true}
```

For a real school deployment, student account creation should be linked to an identity check or an account provisioned by staff; this demo signup uses the roll number and matching student name to link an already-existing student row.
