from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from students import views

urlpatterns = [
    path("", views.home, name="home"),
    path("teacher/", views.teacher_placeholder, name="teacher-placeholder"),
    path("teacher/register/", views.teacher_signup, name="teacher-register"),
    path("teacher/login/", views.teacher_login, name="teacher-login"),
    path("teacher/dashboard/", views.teacher_dashboard, name="teacher-dashboard"),
    path("teacher/students/<int:pk>/", views.teacher_student_detail, name="teacher-student-detail"),
    path("register/", views.register_student, name="register"),
    path("login/", views.student_login, name="login"),
    path("logout/", views.student_logout, name="logout"),
    path("student/profile/", views.student_profile, name="student-profile"),
    path("students/<int:pk>/", views.student_page, name="student-page"),
    path("student/next-period/", views.student_next_period, name="student-next-period"),
    path("announcements/mark-read/", views.mark_announcements_read, name="announcements-mark-read"),
    path("complaints/submit/", views.submit_complaint, name="complaint-submit"),
    path("feedback/submit/", views.submit_feedback, name="feedback-submit"),
    path("api/students/", views.students_collection, name="students"),
    path("api/students/<int:pk>/", views.student_detail, name="student-detail"),
    path("api/subjects/", views.subjects_collection, name="subjects"),
    path("api/subjects/<int:pk>/", views.subject_detail, name="subject-detail"),
    path("api/marks/", views.marks_collection, name="marks"),
    path("api/marks/<int:pk>/", views.mark_detail, name="mark-detail"),
    path("api/assessment-marks/", views.assessment_marks_collection, name="assessment-marks"),
    path("api/assessment-marks/<int:pk>/", views.assessment_mark_detail, name="assessment-mark-detail"),
    path("api/attendance/", views.attendance_collection, name="attendance"),
    path("api/attendance/<int:pk>/", views.attendance_detail, name="attendance-detail"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
