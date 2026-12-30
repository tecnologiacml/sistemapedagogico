from django.urls import path

from . import professores, views

app_name = "notas"
urlpatterns = [
    path("", views.lancar, name="lancar"),
    path("importar/", views.importar, name="importar"),
    path("disciplinas/", views.disciplinas, name="disciplinas"),
    path("disciplinas/<int:pk>/", professores.editar, name="editar_disciplina"),
    path("modelo.csv", views.modelo_csv, name="modelo"),
]