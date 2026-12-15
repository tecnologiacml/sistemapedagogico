from django.urls import path

from . import views

app_name = "encontros"

urlpatterns = [
    path("", views.EncontroListView.as_view(), name="lista"),
    path("novo/", views.EncontroCreateView.as_view(), name="criar"),
    path("indicadores/", views.IndicadoresAcompanhamentoView.as_view(), name="indicadores"),
    path("indicadores/orientacao/", views.IndicadoresOrientacaoView.as_view(), name="indicadores_orientacao"),
    path("exportar/", views.ExportarEncontrosView.as_view(), name="exportar"),
    path("buscar-aluno/", views.BuscarAlunoView.as_view(), name="buscar_aluno"),
    path("aluno/<int:pk>/", views.AlunoEncontrosView.as_view(), name="aluno"),
    path("<int:pk>/", views.EncontroDetailView.as_view(), name="detalhe"),
]
