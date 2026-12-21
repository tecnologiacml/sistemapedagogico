from django.urls import path

from . import views

app_name = "questionarios"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.criar, name="criar"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/perguntas/nova/", views.pergunta_nova, name="pergunta_nova"),
    path("<int:pk>/perguntas/<int:pergunta_id>/editar/", views.pergunta_editar, name="pergunta_editar"),
    path("<int:pk>/perguntas/<int:pergunta_id>/excluir/", views.pergunta_excluir, name="pergunta_excluir"),
    path("<int:pk>/enviar/", views.enviar, name="enviar"),
    path("<int:pk>/duplicar/", views.duplicar, name="duplicar"),
    path("<int:pk>/aprovar/", views.aprovar, name="aprovar"),
    path("<int:pk>/devolver/", views.devolver, name="devolver"),
    path("<int:pk>/encerrar/", views.encerrar, name="encerrar"),
    path("<int:pk>/aplicar/", views.aplicar, name="aplicar"),
]