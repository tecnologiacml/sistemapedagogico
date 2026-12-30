from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Prefetch, ProtectedError, Q
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.utils import timezone
from apps.notas.ficha import quadros_notas
from apps.questionarios.models import AplicacaoAluno, Resposta
from django.views.generic import (
    CreateView, DeleteView, DetailView, ListView, UpdateView,
)

from apps.turmas.models import AnoLetivo, Matricula, Serie, Turma, Unidade
from apps.turmas.services import MatriculaInvalida, matricular
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import PerfilRequiredMixin
from apps.usuarios.models import RegistroAuditoria

from .forms import AlunoForm, ResponsavelForm
from .models import Aluno
from .validators import somente_digitos

A = RegistroAuditoria.Acao


class PodeEditarMixin(PerfilRequiredMixin):
    permissao = "pode_editar_alunos"


class PodeExcluirMixin(PerfilRequiredMixin):
    permissao = "pode_excluir_alunos"


class AlunoListView(LoginRequiredMixin, ListView):
    """Lista de alunos com busca (nome, R.A., CPF) e filtros pela matrícula ATUAL: ano, unidade, série e turma."""

    model = Aluno
    paginate_by = 20

    def _inteiro(self, nome):
        valor = self.request.GET.get(nome, "")
        return int(valor) if valor.isdigit() else None

    def get_queryset(self):
        atual = Prefetch(
            "matriculas",
            queryset=Matricula.objects.filter(situacao=Matricula.Situacao.ATIVA).select_related(
                "turma__serie", "turma__unidade", "turma__ano_letivo"
            ),
            to_attr="matricula_atual",
        )
        qs = (
            Aluno.objects.select_related("responsavel", "responsavel_pedagogico")
            .prefetch_related(atual)
            .order_by("nome")
        )

        # Busca: cada palavra precisa aparecer no nome, no R.A. ou (se tiver números) no CPF.
        # Assim "silva maria" acha "Maria Silva", e dois homônimos aparecem separados na lista.
        self.q = self.request.GET.get("q", "").strip()
        for palavra in self.q.split():
            filtro = Q(nome__icontains=palavra) | Q(ra__icontains=palavra)
            digitos = somente_digitos(palavra)
            if digitos:
                filtro |= Q(cpf__contains=digitos)
            qs = qs.filter(filtro)

        # Filtros: valem para a matrícula ativa do aluno (todos na mesma matrícula).
        self.filtros = {
            "ano": self._inteiro("ano"),
            "unidade": self._inteiro("unidade"),
            "serie": self._inteiro("serie"),
            "turma": self._inteiro("turma"),
        }
        condicoes = {}
        if self.filtros["ano"]:
            condicoes["matriculas__turma__ano_letivo_id"] = self.filtros["ano"]
        if self.filtros["unidade"]:
            condicoes["matriculas__turma__unidade_id"] = self.filtros["unidade"]
        if self.filtros["serie"]:
            condicoes["matriculas__turma__serie_id"] = self.filtros["serie"]
        if self.filtros["turma"]:
            condicoes["matriculas__turma_id"] = self.filtros["turma"]
        if condicoes:
            qs = qs.filter(matriculas__situacao=Matricula.Situacao.ATIVA, **condicoes)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.q
        ctx.update({f"{nome}_sel": valor or "" for nome, valor in self.filtros.items()})
        ctx["filtros_ativos"] = bool(self.q) or any(self.filtros.values())
        ctx["anos"] = AnoLetivo.objects.all()
        ctx["unidades"] = Unidade.objects.filter(ativa=True)
        ctx["series"] = Serie.objects.all()
        ctx["turmas"] = Turma.objects.filter(ativa=True).select_related("unidade", "ano_letivo")
        return ctx


class AlunoDetailView(LoginRequiredMixin, DetailView):
    model = Aluno
    queryset = Aluno.objects.select_related("responsavel", "responsavel_pedagogico").prefetch_related(
        "matriculas__turma__serie", "matriculas__turma__unidade", "matriculas__turma__ano_letivo"
    )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        u = self.request.user

        ctx["quadros_notas"] = quadros_notas(self.object, u)
        # US-049 e RN-14: só o tutor responsável por este aluno vê as respostas
        pode = (
            u.eh_tutor
            and u.pode_ver_conteudo_pedagogico
            and self.object.responsavel_pedagogico_id == u.pk
        )
        ctx["pode_ver_respostas"] = pode
        if pode:
            ctx["questionarios_respondidos"] = (
                AplicacaoAluno.objects.filter(aluno=self.object, situacao=AplicacaoAluno.Situacao.RESPONDIDO)
                .select_related("aplicacao__questionario")
                .prefetch_related(Prefetch(
                    "respostas",
                    queryset=Resposta.objects.select_related("pergunta", "opcao")
                    .order_by("pergunta__ordem", "pergunta_id"),
                ))
                .order_by("-respondido_em")
            )
        return ctx


class AlunoSalvarMixin(PodeEditarMixin):
    """Cuida do formulário do aluno + (opcionalmente) do formulário do responsável + a turma."""

    form_class = AlunoForm
    success_url = reverse_lazy("alunos:lista")
    mensagem_sucesso = ""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("resp_form", ResponsavelForm(prefix="resp"))
        return contexto

    def post(self, request, *args, **kwargs):
        self.object = self.get_object() if "pk" in self.kwargs else None
        form = self.get_form()
        cadastrar_novo = request.POST.get("responsavel_opcao") == "novo"
        resp_form = ResponsavelForm(request.POST, prefix="resp") if cadastrar_novo else ResponsavelForm(prefix="resp")

        aluno_ok = form.is_valid()
        resp_ok = resp_form.is_valid() if cadastrar_novo else True

        if aluno_ok and resp_ok:
            try:
                return self._salvar(form, resp_form if cadastrar_novo else None)
            except MatriculaInvalida as erro:
                # a transação inteira foi desfeita (aluno, responsável e matrícula): nada ficou pela metade
                if "pk" not in self.kwargs:
                    self.object = None
                form.add_error("turma", str(erro))
        return self.render_to_response(self.get_context_data(form=form, resp_form=resp_form))

    @staticmethod
    def _campos_alterados(form):
        """Só os NOMES dos campos que mudaram: o log não guarda dado pessoal (RNF-006)."""
        return [
            {"campo": str(form.fields[nome].label or nome), "antes": "", "depois": "alterado"}
            for nome in form.changed_data
        ]

    @transaction.atomic
    def _salvar(self, form, resp_form):
        opcao = form.cleaned_data["responsavel_opcao"]
        aluno = form.save(commit=False)
        novo = aluno.pk is None

        # Turma: só troca se escolheu uma turma diferente da matrícula ativa
        turma = form.cleaned_data.get("turma")
        atual = form.atual
        trocar_turma = turma is not None and (atual is None or atual.turma_id != turma.pk)
        if trocar_turma:
            aluno.serie = turma.serie.nome  # a série acompanha a turma

        if opcao == "novo":
            aluno.responsavel = resp_form.save()
        elif opcao == "existente":
            aluno.responsavel = form.cleaned_data["responsavel_existente"]
        elif opcao == "nenhum":
            aluno.responsavel = None
        # "manter": não mexe no responsável atual

        aluno.save()
        self.object = aluno

        if trocar_turma:
            data = timezone.localdate()
            if atual:
                data = max(data, atual.data_inicio)  # mesma regra da tela "Trocar de turma"
            matricular(aluno, turma, data)  # a mesma função do botão do detalhe: preserva o histórico

        campos = [] if novo else self._campos_alterados(form)
        if novo or campos:
            registrar_evento(
                self.request.user,
                A.ALUNO_CRIADO if novo else A.ALUNO_EDITADO,
                objeto=f"Aluno #{aluno.pk}",
                alteracoes=campos,
            )

        messages.success(self.request, self.mensagem_sucesso)
        return HttpResponseRedirect(self.get_success_url())


class AlunoCreateView(AlunoSalvarMixin, CreateView):
    model = Aluno
    mensagem_sucesso = "Aluno cadastrado com sucesso."


class AlunoUpdateView(AlunoSalvarMixin, UpdateView):
    model = Aluno
    mensagem_sucesso = "Aluno atualizado com sucesso."


class AlunoDeleteView(PodeExcluirMixin, DeleteView):
    model = Aluno
    success_url = reverse_lazy("alunos:lista")

    def form_valid(self, form):
        try:
            with transaction.atomic():
                registrar_evento(
                    self.request.user, A.ALUNO_EXCLUIDO, objeto=f"Aluno #{self.object.pk}",
                )
                resposta = super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "Este aluno tem registros ligados a ele (encontros, intervenções ou matrículas) "
                "e não pode ser excluído.",
            )
            return HttpResponseRedirect(self.get_success_url())
        messages.success(self.request, "Aluno excluído.")
        return resposta