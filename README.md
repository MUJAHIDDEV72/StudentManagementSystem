# Student Management System

A small Django project for the existing PostgreSQL `public.student`, `public.subject`, `public.mark`, and `public.attendance` tables. The models are unmanaged, so Django does not create, migrate, or alter these tables.

## Run locally (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DB_NAME = "postgres"
$env:DB_USER = "postgres"
$env:DB_PASSWORD = "your-postgres-password"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Set `DB_PASSWORD` in your shell to the password for your local database; credentials are not stored in the project. The database and user default to `postgres`, and host and port default to `localhost:5432`.

## API

All request and response bodies use JSON. Collection endpoints accept `GET` and `POST`. Item endpoints accept `GET`, `PUT`, `PATCH`, and `DELETE`. `PUT` replaces the editable fields; `PATCH` changes only supplied fields. Duplicate unique values return HTTP 409, and missing records return HTTP 404.

| Resource | Collection | Item |
|---|---|---|
| Students | `/api/students/` | `/api/students/{id}/` |
| Subjects | `/api/subjects/` | `/api/subjects/{id}/` |
| Marks | `/api/marks/` | `/api/marks/{id}/` |
| Attendance | `/api/attendance/` | `/api/attendance/{id}/` |

Student detail includes associated `marks` and `attendance`. Marks and attendance collections can be filtered with `?student_id={id}`.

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

```json
{"student_id": 1, "date": "2026-12-07", "present": true}
```

Only run against a trusted local environment as configured: this starter project has no authentication or authorization. Do not expose it directly to the public internet.
