from django.urls import path

from . import views

app_name = "portal_aluno"

urlpatterns = [
    path("", views.InicioAlunoView.as_view(), name="inicio"),
    path("questionarios/<int:pk>/", views.QuestionarioAlunoView.as_view(), name="questionario"),
    path("questionarios/", views.QuestionariosAlunoView.as_view(), name="questionarios"),
]

