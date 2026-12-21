from django.urls import path

from . import views

app_name = "usuarios"

urlpatterns = [
    path("", views.UsuarioListView.as_view(), name="lista"),
    path("novo/", views.UsuarioCreateView.as_view(), name="criar"),
    path("senha/", views.SenhaView.as_view(), name="senha"),
    path("auditoria/", views.AuditoriaListView.as_view(), name="auditoria"),
    path("aluno/<int:pk>/acesso/", views.AcessoAlunoView.as_view(), name="acesso_aluno"),
    path("<int:pk>/editar/", views.UsuarioUpdateView.as_view(), name="editar"),
    path("<int:pk>/excluir/", views.UsuarioDeleteView.as_view(), name="excluir"),
]