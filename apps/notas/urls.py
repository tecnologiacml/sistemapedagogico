from django.urls import path

from . import boletim, edicao, por_turma, professores, views

app_name = "notas"
urlpatterns = [
    path("", views.lancar, name="lancar"),
    path("importar/", views.importar, name="importar"),
    path("disciplinas/", views.disciplinas, name="disciplinas"),
    path("disciplinas/<int:pk>/", professores.editar, name="editar_disciplina"),
    path("boletim/", boletim.importar_boletim, name="boletim"),
    path("modelo.csv", views.modelo_csv, name="modelo"),
    path("editar/<int:pk>/", edicao.editar_nota, name="editar_nota"),
    path("por-turma/", por_turma.por_turma, name="por_turma"),
]