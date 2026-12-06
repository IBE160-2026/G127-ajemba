from django.urls import path

from . import views

urlpatterns = [
    path("upload/", views.upload, name="upload"),
    path("<int:lecture_id>/", views.lecture_detail, name="lecture_detail"),
    path("<int:lecture_id>/summary/", views.lecture_summary, name="lecture_summary"),
    path("<int:lecture_id>/retry/", views.retry, name="lecture_retry"),
    path("<int:lecture_id>/quiz/choice/", views.quiz_choice, name="quiz_choice"),
    path("<int:lecture_id>/quiz/choice/start/", views.quiz_start, name="quiz_start"),
    path("<int:lecture_id>/quiz/choice/retry/", views.quiz_retry, name="quiz_retry"),
    path("<int:lecture_id>/quiz/choice/answer/", views.quiz_answer, name="quiz_answer"),
    path("<int:lecture_id>/quiz/choice/skip/", views.quiz_skip, name="quiz_skip"),
    path("<int:lecture_id>/quiz/choice/next/", views.quiz_next, name="quiz_next"),
    path("<int:lecture_id>/results/", views.lecture_results, name="lecture_results"),
    path("<int:lecture_id>/results/again/", views.results_again, name="results_again"),
]
