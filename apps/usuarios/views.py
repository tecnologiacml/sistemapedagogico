from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetConfirmView
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView
from django.utils.dateparse import parse_date

from apps.alunos.models import Aluno

from . import acesso_aluno
from .auditoria import dados_iniciais, diferencas, registrar, snapshot
from .forms import SenhaForm, UsuarioCriarForm, UsuarioEditarForm
from .mixins import PerfilRequiredMixin
from .models import RegistroAuditoria, Usuario


class _SoAdministrador(PerfilRequiredMixin):
    permissao = "pode_gerenciar_usuarios"
    model = Usuario
    success_url = reverse_lazy("usuarios:lista")


class UsuarioListView(_SoAdministrador, ListView):
    """Lista os ativos (paginada); os inativos ficam numa seção recolhida."""

    paginate_by = 20

    def _filtrar(self, qs):
        qs = qs.exclude(perfil=Usuario.Perfil.ALUNO)  # contas de aluno têm tela própria (acesso do aluno)
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) | Q(last_name__icontains=q)
                | Q(username__icontains=q) | Q(email__icontains=q)
            )
        return qs.order_by("first_name", "username")

    def get_queryset(self):
        return self._filtrar(Usuario.objects.filter(is_active=True))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        inativos = self._filtrar(Usuario.objects.filter(is_active=False))
        ctx["q"] = self.request.GET.get("q", "").strip()
        ctx["total_ativos"] = ctx["paginator"].count
        ctx["inativos"] = inativos
        ctx["total_inativos"] = inativos.count()
        return ctx


class UsuarioCreateView(_SoAdministrador, CreateView):
    form_class = UsuarioCriarForm

    def form_valid(self, form):
        messages.success(
            self.request,
            "Usuário cadastrado. Passe o usuário e a senha para a pessoa por um canal seguro.",
        )
        with transaction.atomic():
            resposta = super().form_valid(form)
            registrar(
                self.object, self.request.user, RegistroAuditoria.Acao.CRIADO,
                dados_iniciais(snapshot(self.object)),
            )
        return resposta


class UsuarioUpdateView(_SoAdministrador, UpdateView):
    form_class = UsuarioEditarForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["usuario_logado"] = self.request.user
        return kwargs

    def get_queryset(self):
        return Usuario.objects.exclude(perfil=Usuario.Perfil.ALUNO)

    def get_object(self, queryset=None):
        usuario = super().get_object(queryset)
        # foto de antes de o formulário mexer na instância
        self._antes = snapshot(usuario)
        return usuario

    def form_valid(self, form):
        messages.success(self.request, "Usuário atualizado.")
        with transaction.atomic():
            resposta = super().form_valid(form)
            mudancas = diferencas(self._antes, snapshot(self.object))
            if mudancas:
                registrar(self.object, self.request.user, RegistroAuditoria.Acao.ALTERADO, mudancas)
            if form.cleaned_data.get("nova_senha"):
                registrar(self.object, self.request.user, RegistroAuditoria.Acao.SENHA_REDEFINIDA)
        return resposta


class UsuarioDeleteView(_SoAdministrador, DeleteView):
    """Só exclui conta inativa, que não seja superusuário nem a própria pessoa logada."""

    template_name = "usuarios/usuario_confirm_delete.html"

    def get_queryset(self):
        return (
            Usuario.objects.filter(is_active=False, is_superuser=False)
            .exclude(pk=self.request.user.pk)
            .exclude(perfil=Usuario.Perfil.ALUNO)
        )

    def post(self, request, *args, **kwargs):
        usuario = self.get_object()
        nome = usuario.get_full_name() or usuario.username
        try:
            with transaction.atomic():
                registrar(
                    usuario, request.user, RegistroAuditoria.Acao.EXCLUIDO,
                    dados_iniciais(snapshot(usuario)),
                )
                usuario.delete()
        except ProtectedError:
            messages.error(
                request,
                f"{nome} tem registros ligados a ela no sistema e não pode ser excluída. "
                "Mantenha a conta inativa.",
            )
            return redirect(self.success_url)
        messages.success(request, f"Usuário {nome} excluído. O histórico de alterações foi mantido.")
        return redirect(self.success_url)


class AuditoriaListView(PerfilRequiredMixin, ListView):
    """Trilha de auditoria (US-042). Administrador e gestor pedagógico consultam; os demais recebem 403."""

    model = RegistroAuditoria
    template_name = "usuarios/auditoria_list.html"
    paginate_by = 30

    def test_func(self):
        u = self.request.user
        return u.pode_gerenciar_usuarios or u.pode_ver_auditoria

    def _data(self, nome):
        """Lê uma data (AAAA-MM-DD) da URL; valor inválido é ignorado."""
        try:
            return parse_date(self.request.GET.get(nome, "").strip())
        except ValueError:
            return None

    def get_queryset(self):
        qs = RegistroAuditoria.objects.select_related("alvo", "feito_por")
        usuario = self.request.GET.get("usuario", "")
        if usuario.isdigit():
            qs = qs.filter(alvo_id=int(usuario))
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(alvo_username__icontains=q) | Q(feito_por_username__icontains=q)
                | Q(objeto__icontains=q)
            )
        acao = self.request.GET.get("acao", "")
        if acao in RegistroAuditoria.Acao.values:
            qs = qs.filter(acao=acao)
        resultado = self.request.GET.get("resultado", "")
        if resultado in RegistroAuditoria.Resultado.values:
            qs = qs.filter(resultado=resultado)
        data_de = self._data("data_de")
        if data_de:
            qs = qs.filter(em__date__gte=data_de)
        data_ate = self._data("data_ate")
        if data_ate:
            qs = qs.filter(em__date__lte=data_ate)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        usuario = self.request.GET.get("usuario", "")
        data_de, data_ate = self._data("data_de"), self._data("data_ate")
        ctx["q"] = self.request.GET.get("q", "").strip()
        ctx["usuario_sel"] = usuario if usuario.isdigit() else ""
        ctx["acoes"] = RegistroAuditoria.Acao.choices
        ctx["resultados"] = RegistroAuditoria.Resultado.choices
        ctx["acao_sel"] = self.request.GET.get("acao", "")
        ctx["resultado_sel"] = self.request.GET.get("resultado", "")
        ctx["data_de"] = data_de.isoformat() if data_de else ""
        ctx["data_ate"] = data_ate.isoformat() if data_ate else ""
        # filtros atuais sem o "page", para os links da paginação
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx["querystring"] = params.urlencode()
        ctx["tem_filtro"] = bool(params)
        return ctx


class EntradaView(LoginView):
    """Tela de entrada: antes do formulário, a pessoa escolhe se entra como aluno(a) ou como equipe da escola.

    - Com o acesso de alunos desligado (PERFIL_ALUNO_HABILITADO=False) a tela é a de sempre, um formulário só.
    - Com ele ligado: /login/ mostra a escolha; /login/?tipo=aluno e /login/?tipo=equipe mostram cada formulário.
    - Cada formulário só aceita o seu público: a conta de aluno não entra pela equipe, e a conta da equipe
      não entra pelo formulário do aluno. É conforto e clareza: a barreira de verdade continua no
      servidor (AlunoSoAreaDoAlunoMiddleware e as permissões de cada tela).
    - Um POST sem "tipo" (links e favoritos antigos) funciona como antes.
    """

    template_name = "registration/login.html"
    redirect_field_name = "ignorar"
    TIPOS = ("aluno", "equipe")

    @staticmethod
    def _aluno_habilitado():
        return getattr(settings, "PERFIL_ALUNO_HABILITADO", False)

    def _pedido(self, origem):
        valor = (origem.get("tipo") or "").strip()
        return valor if valor in self.TIPOS else ""

    def _tipo_postado(self):
        """"aluno" ou "equipe" quando o formulário veio de uma das duas entradas; vazio nos demais casos."""
        return self._pedido(self.request.POST) if self._aluno_habilitado() else ""

    def tipo_da_tela(self):
        """"escolha", "aluno", "equipe" ou "geral" (formulário único, como antes)."""
        if not self._aluno_habilitado():
            return "geral"
        if self.request.method == "POST":
            return self._pedido(self.request.POST) or "geral"
        return self._pedido(self.request.GET) or "escolha"

    def form_valid(self, form):
        tipo = self._tipo_postado()
        usuario = form.get_user()
        if tipo == "aluno" and not usuario.eh_aluno:
            form.add_error(None, "Entrada de aluno recusada.")  # na tela: mensagem genérica de senha incorreta
            return self.form_invalid(form)
        if tipo == "equipe" and usuario.eh_aluno:
            self._equipe_com_conta_de_aluno = True
            form.add_error(None, "Entrada da equipe recusada.")
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tipo"] = self.tipo_da_tela()
        ctx["equipe_com_conta_de_aluno"] = getattr(self, "_equipe_com_conta_de_aluno", False)
        return ctx


class SenhaView(LoginRequiredMixin, PasswordChangeView):
    """Qualquer pessoa logada troca a própria senha. Quem entrou com senha provisória é levado até aqui."""

    template_name = "usuarios/senha.html"
    form_class = SenhaForm
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        resposta = super().form_valid(form)
        usuario = self.request.user
        if usuario.precisa_trocar_senha:
            usuario.precisa_trocar_senha = False
            usuario.save(update_fields=["precisa_trocar_senha"])
        registrar(usuario, usuario, RegistroAuditoria.Acao.SENHA_ALTERADA)
        messages.success(self.request, "Senha alterada com sucesso.")
        return resposta

class RedefinirSenhaConfirmaView(PasswordResetConfirmView):
    """Fim do "esqueci minha senha" por e-mail: a senha nova é da própria pessoa, então não pede troca de novo."""

    def form_valid(self, form):
        resposta = super().form_valid(form)
        Usuario.objects.filter(pk=form.user.pk, precisa_trocar_senha=True).update(precisa_trocar_senha=False)
        return resposta


class AcessoAlunoView(PerfilRequiredMixin, TemplateView):
    """Criar o acesso do aluno, gerar nova senha provisória e ativar/desativar a conta.

    A senha provisória aparece UMA vez, na resposta ao clique (não é guardada em texto em lugar nenhum).
    """

    permissao = "pode_gerenciar_acesso_aluno"
    template_name = "usuarios/acesso_aluno.html"

    def _aluno(self):
        return get_object_or_404(Aluno.objects.select_related("usuario"), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        aluno = kwargs.get("aluno") or self._aluno()
        ctx.update({
            "aluno": aluno,
            "conta": aluno.usuario,
            "habilitado": acesso_aluno.habilitado(),
            "identificador": acesso_aluno.login_do_aluno(aluno),
        })
        return ctx

    def post(self, request, *args, **kwargs):
        aluno = self._aluno()
        acao = request.POST.get("acao", "")
        extra = {}
        try:
            if acao == "criar":
                conta, senha = acesso_aluno.criar_acesso(aluno, request.user)
                extra = {"senha_provisoria": senha, "sucesso": "Acesso criado."}
            elif acao == "nova_senha":
                conta, senha = acesso_aluno.nova_senha_provisoria(aluno, request.user)
                extra = {"senha_provisoria": senha, "sucesso": "Nova senha provisória gerada."}
            elif acao in ("ativar", "desativar"):
                acesso_aluno.definir_situacao(aluno, request.user, ativo=(acao == "ativar"))
                extra = {"sucesso": "Acesso ativado." if acao == "ativar" else "Acesso desativado."}
            else:
                raise acesso_aluno.ErroAcesso("Ação inválida.")
        except acesso_aluno.ErroAcesso as erro:
            extra = {"erro": str(erro)}
        aluno = self._aluno()  # recarrega: a conta pode ter sido criada agora
        return self.render_to_response(self.get_context_data(aluno=aluno, **extra))
