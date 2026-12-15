import logging
from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

logger = logging.getLogger(__name__)


def registrar_acesso_negado(request, permissao=None):
    """Grava o acesso negado (US-042). Nunca atrapalha a resposta 403 se o registro falhar."""
    try:
        from .auditoria import registrar_evento
        from .models import RegistroAuditoria

        alteracoes = [{"campo": "Permissão exigida", "antes": "", "depois": permissao}] if permissao else []
        registrar_evento(
            request.user, RegistroAuditoria.Acao.ACESSO_NEGADO,
            objeto=f"{request.method} {request.path}",
            alteracoes=alteracoes,
            resultado=RegistroAuditoria.Resultado.NEGADO,
        )
    except Exception:
        logger.exception("Falha ao registrar acesso negado")


def exige_permissao(permissao):
    """Versão para views de função do PerfilRequiredMixin: a mesma regra, conferida no servidor.

    Sem login -> tela de entrada. Logado sem a permissão -> 403 (e registro de acesso negado).
    """

    def decorador(view):
        @wraps(view)
        def interna(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not getattr(request.user, permissao, False):
                registrar_acesso_negado(request, permissao)
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return interna

    return decorador


class PerfilRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Exige login e uma permissão do usuário (verificada no servidor).

    Defina `permissao` com o nome de uma propriedade booleana de Usuario.
    Sem login -> redireciona ao login. Logado sem permissão -> 403 (e registro de acesso negado).
    """

    permissao = None

    def test_func(self):
        if self.permissao is None:
            return True
        return getattr(self.request.user, self.permissao, False)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            registrar_acesso_negado(self.request, self.permissao)
        return super().handle_no_permission()