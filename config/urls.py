from django.urls import include, path

from .views import demo, home, lecture_status, lectures, quiz_status

urlpatterns = [
    path("", home, name="home"),
    path("demo/", demo, name="demo"),
    path("lectures/", lectures, name="lectures"),
    path("status/lecture/<int:lecture_id>/", lecture_status, name="lecture_status"),
    path("status/quiz/<int:lecture_id>/", quiz_status, name="quiz_status"),
    path("lectures/", include("lectures.urls")),
    path("accounts/", include("accounts.urls")),
]
