
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.alunos.models import Aluno

from .forms import DevolucaoForm, IntervencaoForm, tutores
from .models import Intervencao


def _negar(request):
    """Sem permissão: volta ao início com um aviso."""
    messages.warning(request, "Você não tem acesso a esta página.")
    return redirect("home")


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

        intervencao.save()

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
@require_POST
def autorizar_intervencao(request, pk):

    if not request.user.pode_autorizar_intervencoes:
        return _negar(request)

    i = get_object_or_404(
        Intervencao,
        pk=pk,
        situacao=Intervencao.Situacao.PROPOSTA,
    )

    i.situacao = Intervencao.Situacao.AUTORIZADA
    i.decidido_por = request.user
    i.decidido_em = timezone.now()
    i.motivo_devolucao = ""

    i.save()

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

        i.situacao = Intervencao.Situacao.DEVOLVIDA
        i.motivo_devolucao = form.cleaned_data["motivo"]
        i.decidido_por = request.user
        i.decidido_em = timezone.now()

        i.save()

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
