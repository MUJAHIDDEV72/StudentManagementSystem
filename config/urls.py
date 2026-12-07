from django.urls import path
from students import views

urlpatterns = [
    path("", views.home, name="home"),
    path("api/students/", views.students_collection, name="students"),
    path("api/students/<int:pk>/", views.student_detail, name="student-detail"),
    path("api/subjects/", views.subjects_collection, name="subjects"),
    path("api/subjects/<int:pk>/", views.subject_detail, name="subject-detail"),
    path("api/marks/", views.marks_collection, name="marks"),
    path("api/marks/<int:pk>/", views.mark_detail, name="mark-detail"),
    path("api/attendance/", views.attendance_collection, name="attendance"),
    path("api/attendance/<int:pk>/", views.attendance_detail, name="attendance-detail"),
]
