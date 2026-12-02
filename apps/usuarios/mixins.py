from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def exige_permissao(permissao):
    """Versão para views de função do PerfilRequiredMixin: a mesma regra, conferida no servidor.

    Sem login -> tela de entrada. Logado sem a permissão -> 403.
    """

    def decorador(view):
        @wraps(view)
        def interna(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not getattr(request.user, permissao, False):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return interna

    return decorador


class PerfilRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Exige login e uma permissão do usuário (verificada no servidor).

    Defina `permissao` com o nome de uma propriedade booleana de Usuario.
    Sem login -> redireciona ao login. Logado sem permissão -> 403.
    """

    permissao = None

    def test_func(self):
        if self.permissao is None:
            return True
        return getattr(self.request.user, self.permissao, False)
