from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from apps.inicio.views import InicioView
from apps.usuarios.views import EntradaView, RedefinirSenhaConfirmaView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", EntradaView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("alunos/", include("apps.alunos.urls")),
    path("importacao/", include("apps.importacao.urls")),
    path("encontros/", include("apps.encontros.urls")),
    path("usuarios/", include("apps.usuarios.urls")),
    path("turmas/", include("apps.turmas.urls")),
    path("notas/", include("apps.notas.urls")),
    path("aluno/", include("apps.portal_aluno.urls")),
    path("", InicioView.as_view(), name="home"),
    path("senha/esqueci/", auth_views.PasswordResetView.as_view(
    template_name="usuarios/senha_esqueci.html",
    email_template_name="usuarios/email_redefinir_senha.txt",
    subject_template_name="usuarios/email_redefinir_assunto.txt",
    success_url="/senha/esqueci/enviado/",
), name="password_reset"),

path("senha/esqueci/enviado/", auth_views.PasswordResetDoneView.as_view(
    template_name="usuarios/senha_enviado.html",
), name="password_reset_done"),

path("senha/redefinir/<uidb64>/<token>/", RedefinirSenhaConfirmaView.as_view(
    template_name="usuarios/senha_redefinir.html",
    success_url="/senha/redefinir/concluido/",
), name="password_reset_confirm"),

path("senha/redefinir/concluido/", auth_views.PasswordResetCompleteView.as_view(
    template_name="usuarios/senha_concluido.html",
), name="password_reset_complete"),

path("questionarios/", include("apps.questionarios.urls")),

path("intervencoes/", include("apps.intervencoes.urls")),
]
