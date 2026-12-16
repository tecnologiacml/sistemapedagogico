from django.urls import path

from . import views, views_encontros, views_ra

app_name = "importacao"

urlpatterns = [
    # Alunos (existente; agora aceita CSV e XLSX)
    path("alunos/", views.importar, name="importar"),
    path("alunos/modelo.csv", views.modelo_csv, name="modelo"),
    path("alunos/historico/", views.historico, name="historico"),
    path("alunos/<int:pk>/previa/", views.previa, name="previa"),
    path("alunos/<int:pk>/resultado/", views.resultado, name="resultado"),
    path("alunos/<int:pk>/rejeitadas.csv", views.erros_csv, name="erros_csv"),
    # RA dos alunos (nova): casa a planilha "Registro de Alunos (RA)" com os alunos já cadastrados
    path("ra/", views_ra.importar_ra, name="importar_ra"),
    path("ra/<int:pk>/previa/", views_ra.previa_ra, name="previa_ra"),
    path("ra/<int:pk>/resultado/", views_ra.resultado_ra, name="resultado_ra"),
    path("ra/<int:pk>/problemas.csv", views_ra.problemas_ra_csv, name="problemas_ra_csv"),
    # Encontros e orientações
    path("encontros/", views_encontros.importar_encontros, name="importar_encontros"),
    path("encontros/<int:pk>/previa/", views_encontros.previa_encontros, name="previa_encontros"),
    path("encontros/<int:pk>/resultado/", views_encontros.resultado_encontros, name="resultado_encontros"),
    path("encontros/<int:pk>/previa/problemas.csv", views_encontros.problemas_encontros_csv, name="problemas_encontros_csv"),
]