
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed

from apps.alunos.models import Aluno
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import registrar_acesso_negado
from apps.usuarios.models import RegistroAuditoria

from .forms import AplicacaoForm, DevolucaoForm, IntervencaoForm, tutores
from .models import Intervencao

A = RegistroAuditoria.Acao


def _negar(request):
    """Sem permissão: 403, igual ao restante do sistema (RNF-002), com registro do acesso negado."""
    registrar_acesso_negado(request)
    raise PermissionDenied


def _objeto(i):
    """Identificação da intervenção para o log: só números, sem dado pessoal."""
    return f"Intervenção #{i.pk} · aluno #{i.estudante_id}"


def _mudanca_situacao(antes, depois):
    return [{"campo": "Situação", "antes": antes, "depois": depois}]


def _pode_propor(user):
    """Verifica se o usuário pode propor intervenções."""
    return (
        user.pode_propor_intervencoes
        and user.pode_ver_conteudo_pedagogico
    )


def _voltar(request, padrao):
    """Volta para a página de origem, se o endereço for seguro."""
    destino = (
        request.POST.get("next")
        or request.GET.get("next", "")
    )

    if destino and url_has_allowed_host_and_scheme(
        destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(destino)

    return redirect(padrao)


# ---------- US-026: proposta e agendamento (analista) ----------

@login_required
def escolher_aluno(request):
    """Passo 1: o analista escolhe o aluno."""

    if not _pode_propor(request.user):
        return _negar(request)

    aluno_id = request.GET.get("aluno", "")

    if aluno_id.isdigit() and Aluno.objects.filter(pk=aluno_id).exists():
        url = reverse(
            "intervencoes:propor",
            kwargs={"aluno_id": int(aluno_id)}
        )

        next_url = request.GET.get("next", "")

        if next_url:
            url += "?" + urlencode({"next": next_url})

        return redirect(url)

    alunos = Aluno.objects.order_by("nome")

    return render(
        request,
        "intervencoes/escolher_aluno.html",
        {
            "alunos": alunos,
            "next": request.GET.get("next", ""),
        }
    )


@login_required
def propor_intervencao(request, aluno_id):

    if not _pode_propor(request.user):
        return _negar(request)

    estudante = get_object_or_404(Aluno, pk=aluno_id)

    form = IntervencaoForm(
        request.POST or None,
        initial={
            "tutor": estudante.responsavel_pedagogico_id
        },
    )

    if request.method == "POST" and form.is_valid():

        intervencao = form.save(commit=False)

        intervencao.estudante = estudante
        intervencao.analista = request.user
        intervencao.situacao = Intervencao.Situacao.PROPOSTA
        intervencao.unidade = estudante.unidade

        with transaction.atomic():
            intervencao.save()
            registrar_evento(request.user, A.INTERV_PROPOSTA, objeto=_objeto(intervencao))

        messages.success(
            request,
            "Intervenção proposta. Ela aguarda a autorização da coordenação."
        )

        return _voltar(request, "intervencoes:listar")

    return render(
        request,
        "intervencoes/form.html",
        {
            "form": form,
            "estudante": estudante,
            "next": request.GET.get("next", ""),
        },
    )


@login_required
def listar_intervencoes(request):

    user = request.user

    if not user.pode_ver_conteudo_pedagogico or not (
        user.pode_propor_intervencoes
        or user.pode_autorizar_intervencoes
    ):
        return _negar(request)

    qs = Intervencao.objects.select_related(
        "estudante",
        "tutor",
        "analista",
        "decidido_por",
    )

    # Coordenação vê todas.
    # Analista vê somente as próprias propostas.
    if not user.pode_autorizar_intervencoes:
        qs = qs.filter(analista=user)

    situacao = request.GET.get("situacao", "")
    tutor = request.GET.get("tutor", "")

    if situacao:
        qs = qs.filter(situacao=situacao)

    if tutor:
        qs = qs.filter(tutor_id=tutor)

    return render(
        request,
        "intervencoes/lista.html",
        {
            "intervencoes": qs,
            "situacoes": Intervencao.Situacao.choices,
            "tutores": tutores(),
            "situacao_sel": situacao,
            "tutor_sel": tutor,
            "pode_propor": _pode_propor(user),
        },
    )


# ---------- US-052: autorização (coordenação) ----------

@login_required
def fila_autorizacao(request):

    if not request.user.pode_autorizar_intervencoes:
        return _negar(request)

    pendentes = (
        Intervencao.objects.filter(
            situacao=Intervencao.Situacao.PROPOSTA
        )
        .select_related(
            "estudante",
            "tutor",
            "analista",
        )
        .order_by("data_prevista")
    )

    return render(
        request,
        "intervencoes/fila.html",
        {"intervencoes": pendentes},
    )


@login_required
def autorizar_intervencao(request, pk):

    if not request.user.pode_autorizar_intervencoes:
        return _negar(request)

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    i = get_object_or_404(
        Intervencao,
        pk=pk,
        situacao=Intervencao.Situacao.PROPOSTA,
    )

    antes = i.get_situacao_display()

    i.situacao = Intervencao.Situacao.AUTORIZADA
    i.decidido_por = request.user
    i.decidido_em = timezone.now()
    i.motivo_devolucao = ""

    with transaction.atomic():
        i.save()
        registrar_evento(
            request.user, A.INTERV_AUTORIZADA, objeto=_objeto(i),
            alteracoes=_mudanca_situacao(antes, i.get_situacao_display()),
        )

    messages.success(request, "Intervenção autorizada.")

    return _voltar(request, "intervencoes:fila")


@login_required
def devolver_intervencao(request, pk):

    if not request.user.pode_autorizar_intervencoes:
        return _negar(request)

    i = get_object_or_404(
        Intervencao,
        pk=pk,
        situacao=Intervencao.Situacao.PROPOSTA,
    )

    form = DevolucaoForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        antes = i.get_situacao_display()

        i.situacao = Intervencao.Situacao.DEVOLVIDA
        i.motivo_devolucao = form.cleaned_data["motivo"]
        i.decidido_por = request.user
        i.decidido_em = timezone.now()

        # O motivo da devolução fica na própria intervenção; o log não o repete.
        with transaction.atomic():
            i.save()
            registrar_evento(
                request.user, A.INTERV_DEVOLVIDA, objeto=_objeto(i),
                alteracoes=_mudanca_situacao(antes, i.get_situacao_display()),
            )

        messages.success(request, "Intervenção devolvida ao analista.")

        return _voltar(request, "intervencoes:fila")

    return render(
        request,
        "intervencoes/devolver.html",
        {
            "form": form,
            "intervencao": i,
        },
    )

# ---------- US-053: aplicação (tutor) ----------

APLICAVEIS = [Intervencao.Situacao.AUTORIZADA, Intervencao.Situacao.ADIADA]
VISIVEIS_AO_TUTOR = APLICAVEIS + [
    Intervencao.Situacao.APLICADA,
    Intervencao.Situacao.NAO_REALIZADA,
]


def _eh_tutor(user):
    return user.eh_tutor


@login_required
def minhas_intervencoes(request):
    """O tutor vê só as intervenções AUTORIZADAS atribuídas a ele (RN-15)."""
    if not _eh_tutor(request.user):
        return _negar(request)

    qs = (
        Intervencao.objects.filter(
            tutor=request.user, situacao__in=VISIVEIS_AO_TUTOR
        )
        .select_related("estudante", "analista")
        .order_by("data_prevista")
    )

    return render(
        request,
        "intervencoes/minhas.html",
        {
            "pendentes": qs.filter(situacao__in=APLICAVEIS),
            "registradas": qs.exclude(situacao__in=APLICAVEIS),
            "form": AplicacaoForm(),
        },
    )


@login_required
def registrar_aplicacao(request, pk):
    if not _eh_tutor(request.user):
        return _negar(request)

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    # Só a intervenção autorizada (ou adiada) e atribuída a este tutor.
    i = get_object_or_404(
        Intervencao, pk=pk, tutor=request.user, situacao__in=APLICAVEIS
    )

    form = AplicacaoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Escolha uma situação válida.")
        return redirect("intervencoes:minhas")

    antes = i.get_situacao_display()
    i.situacao = form.cleaned_data["situacao"]

    with transaction.atomic():
        i.save(update_fields=["situacao"])
        registrar_evento(
            request.user, A.INTERV_APLICACAO, objeto=_objeto(i),
            alteracoes=_mudanca_situacao(antes, i.get_situacao_display()),
        )

    messages.success(request, "Aplicação registrada.")
    return _voltar(request, "intervencoes:minhas")