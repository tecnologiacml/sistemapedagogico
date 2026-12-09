from django.urls import path

from . import views

app_name = "intervencoes"

urlpatterns = [
    path("", views.listar_intervencoes, name="listar"),
    path("nova/", views.escolher_aluno, name="nova"),
    path("propor/<int:aluno_id>/", views.propor_intervencao, name="propor"),
    path("fila/", views.fila_autorizacao, name="fila"),
    path("<int:pk>/autorizar/", views.autorizar_intervencao, name="autorizar"),
    path("<int:pk>/devolver/", views.devolver_intervencao, name="devolver"),
    path("minhas/", views.minhas_intervencoes, name="minhas"),
    path("<int:pk>/aplicar/", views.registrar_aplicacao, name="aplicar"),
]