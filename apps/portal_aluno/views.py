from django.core.exceptions import ObjectDoesNotExist
from django.views.generic import TemplateView

from apps.usuarios.mixins import PerfilRequiredMixin


class InicioAlunoView(PerfilRequiredMixin, TemplateView):
    """Tela inicial do aluno. Mostra só o que é dele (RNF-004: nada além do necessário).

    Os questionários (US-048) entram na próxima etapa, depois do consentimento dos responsáveis (EN-12).
    """

    permissao = "pode_responder_questionarios"
    template_name = "portal_aluno/inicio.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        try:
            ctx["aluno"] = self.request.user.aluno
        except ObjectDoesNotExist:
            ctx["aluno"] = None
        ctx["questionarios"] = []  # preenchido pela US-048
        return ctx
