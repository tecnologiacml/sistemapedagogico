from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from apps.alunos.models import Aluno

from apps.turmas.models import Matricula
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import registrar_acesso_negado
from apps.usuarios.models import RegistroAuditoria

from .forms import AplicacaoForm, DevolucaoForm, PerguntaForm, QuestionarioForm
from .models import Aplicacao, AplicacaoAluno, OpcaoPergunta, Pergunta, Questionario, Resposta

A = RegistroAuditoria.Acao
S = Questionario.Situacao


# ---------- auxiliares ----------
def _negar(request):
    """Sem permissão: 403 com registro, igual ao restante do sistema (RNF-002)."""
    registrar_acesso_negado(request)
    raise PermissionDenied


def _objeto(q):
    return f"Questionário #{q.pk}"  # só número: nada de conteúdo no log (RNF-006)


def _mudanca(antes, depois):
    return [{"campo": "Situação", "antes": antes, "depois": depois}]


def _pode_modulo(u):
    return u.pode_criar_questionarios or u.pode_aprovar_questionarios or u.pode_aplicar_questionarios


def _visiveis(u):
    """Cada perfil só enxerga o que lhe cabe: autor vê os seus, coordenação vê o que foi enviado,
    tutor vê os aprovados."""
    filtro = Q(pk__in=[])
    if u.pode_criar_questionarios:
        filtro |= Q(criado_por=u)
    if u.pode_aprovar_questionarios:
        filtro |= ~Q(situacao=S.RASCUNHO)
    if u.pode_aplicar_questionarios:
        filtro |= Q(situacao=S.APROVADO)
    return Questionario.objects.filter(filtro).select_related("criado_por", "decidido_por")


def _eh_autor(u, q):
    return u.pode_criar_questionarios and q.criado_por_id == u.pk


def _para_editar(request, pk):
    """Questionário que o usuário pode editar (autor + rascunho/devolvido). Senão, 403."""
    u = request.user
    if not _pode_modulo(u):
        _negar(request)
    q = get_object_or_404(_visiveis(u), pk=pk)
    if not (_eh_autor(u, q) and q.editavel):
        _negar(request)
    return q


def _gravar_alternativas(pergunta, textos):
    pergunta.opcoes.all().delete()
    OpcaoPergunta.objects.bulk_create(
        [OpcaoPergunta(pergunta=pergunta, texto=t, ordem=i) for i, t in enumerate(textos, start=1)]
    )


# ---------- lista e detalhe ----------
@login_required
def lista(request):
    u = request.user
    if not _pode_modulo(u):
        return _negar(request)

    qs = _visiveis(u).annotate(n_perguntas=Count("perguntas", distinct=True))
    situacao = request.GET.get("situacao", "")
    if situacao in S.values:
        qs = qs.filter(situacao=situacao)

    aguardando = []
    if u.pode_aprovar_questionarios:
        aguardando = list(_visiveis(u).filter(situacao=S.EM_APROVACAO))

    return render(request, "questionarios/lista.html", {
        "questionarios": qs,
        "situacoes": S.choices,
        "situacao_sel": situacao,
        "aguardando": aguardando,
    })


@login_required
def detalhe(request, pk):
    u = request.user
    if not _pode_modulo(u):
        return _negar(request)
    q = get_object_or_404(_visiveis(u), pk=pk)

    autor = _eh_autor(u, q)
    editavel = autor and q.editavel

    aplicacoes = (
        q.aplicacoes.select_related("aplicado_por")
        .prefetch_related("destinatarios__turma__serie", "destinatarios__turma__ano_letivo")
        .annotate(
            total=Count("destinatarios"),
            respondidos=Count("destinatarios", filter=Q(destinatarios__situacao=AplicacaoAluno.Situacao.RESPONDIDO)),
        )
    )
    if not (u.pode_criar_questionarios or u.pode_aprovar_questionarios):
        aplicacoes = aplicacoes.filter(aplicado_por=u)  # tutor vê só as suas

    pode_ver_respostas = u.eh_tutor and u.pode_ver_conteudo_pedagogico
    respondidos_meus = []
    if pode_ver_respostas:
        respondidos_meus = (
            AplicacaoAluno.objects.filter(
                aplicacao__questionario=q,
                aluno__responsavel_pedagogico=u,
                situacao=AplicacaoAluno.Situacao.RESPONDIDO,
            )
            .select_related("aluno")
            .prefetch_related(Prefetch(
                "respostas",
                queryset=Resposta.objects.select_related("pergunta", "opcao")
                .order_by("pergunta__ordem", "pergunta_id"),
            ))
            .order_by("aluno__nome")
        )
    return render(request, "questionarios/detalhe.html", {
        "q": q,
        "perguntas": q.perguntas.prefetch_related("opcoes"),
        "aplicacoes": aplicacoes,
        "editavel": editavel,
        "problemas": q.problemas_para_envio() if editavel else [],
        "pode_duplicar": autor,
        "pode_decidir": u.pode_aprovar_questionarios and q.situacao == S.EM_APROVACAO,
        "pode_encerrar": u.pode_aprovar_questionarios and q.situacao == S.APROVADO,
        "pode_aplicar": u.pode_aplicar_questionarios and q.situacao == S.APROVADO,
        "pode_ver_respostas": pode_ver_respostas,
        "respondidos_meus": respondidos_meus,
    })


# ---------- US-046: cadastro (analista) ----------
@login_required
def criar(request):
    if not request.user.pode_criar_questionarios:
        return _negar(request)

    form = QuestionarioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        q = form.save(commit=False)
        q.criado_por = request.user
        q.situacao = S.RASCUNHO
        with transaction.atomic():
            q.save()
            registrar_evento(request.user, A.QUEST_CRIADO, objeto=_objeto(q))
        messages.success(request, "Questionário criado. Agora adicione as perguntas.")
        return redirect("questionarios:detalhe", pk=q.pk)
    return render(request, "questionarios/form.html", {"form": form, "q": None})


@login_required
def editar(request, pk):
    q = _para_editar(request, pk)
    form = QuestionarioForm(request.POST or None, instance=q)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Dados do questionário atualizados.")
        return redirect("questionarios:detalhe", pk=q.pk)
    return render(request, "questionarios/form.html", {"form": form, "q": q})


@login_required
def pergunta_nova(request, pk):
    q = _para_editar(request, pk)
    form = PerguntaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            p = form.save(commit=False)
            p.questionario = q
            p.ordem = (q.perguntas.aggregate(m=Max("ordem"))["m"] or 0) + 1
            p.save()
            _gravar_alternativas(p, form.cleaned_data["lista_alternativas"])
            q.save(update_fields=["atualizado_em"])
        messages.success(request, "Pergunta adicionada.")
        return redirect("questionarios:detalhe", pk=q.pk)
    return render(request, "questionarios/pergunta_form.html", {"form": form, "q": q, "pergunta": None})


@login_required
def pergunta_editar(request, pk, pergunta_id):
    q = _para_editar(request, pk)
    p = get_object_or_404(q.perguntas, pk=pergunta_id)
    form = PerguntaForm(request.POST or None, instance=p)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            p = form.save()
            _gravar_alternativas(p, form.cleaned_data["lista_alternativas"])
            q.save(update_fields=["atualizado_em"])
        messages.success(request, "Pergunta atualizada.")
        return redirect("questionarios:detalhe", pk=q.pk)
    return render(request, "questionarios/pergunta_form.html", {"form": form, "q": q, "pergunta": p})


@login_required
@require_POST
def pergunta_excluir(request, pk, pergunta_id):
    q = _para_editar(request, pk)
    get_object_or_404(q.perguntas, pk=pergunta_id).delete()
    q.save(update_fields=["atualizado_em"])
    messages.success(request, "Pergunta removida.")
    return redirect("questionarios:detalhe", pk=q.pk)


@login_required
@require_POST
def enviar(request, pk):
    q = _para_editar(request, pk)
    problemas = q.problemas_para_envio()
    if problemas:
        for p in problemas:
            messages.error(request, p)
        return redirect("questionarios:detalhe", pk=q.pk)

    antes = q.get_situacao_display()
    q.situacao = S.EM_APROVACAO
    q.motivo_devolucao = ""
    with transaction.atomic():
        q.save()
        registrar_evento(request.user, A.QUEST_ENVIADO, objeto=_objeto(q),
                         alteracoes=_mudanca(antes, q.get_situacao_display()))
    messages.success(request, "Enviado para a aprovação da coordenação.")
    return redirect("questionarios:detalhe", pk=q.pk)


@login_required
@require_POST
def duplicar(request, pk):
    u = request.user
    if not _pode_modulo(u):
        return _negar(request)
    q = get_object_or_404(_visiveis(u), pk=pk)
    if not _eh_autor(u, q):
        return _negar(request)

    with transaction.atomic():
        copia = Questionario.objects.create(
            titulo=f"{q.titulo} (cópia)"[:200], descricao=q.descricao,
            criado_por=u, situacao=S.RASCUNHO, origem=q,
        )
        for p in q.perguntas.prefetch_related("opcoes"):
            nova = Pergunta.objects.create(
                questionario=copia, ordem=p.ordem, texto=p.texto, tipo=p.tipo, obrigatoria=p.obrigatoria
            )
            OpcaoPergunta.objects.bulk_create(
                [OpcaoPergunta(pergunta=nova, texto=o.texto, ordem=o.ordem) for o in p.opcoes.all()]
            )
        registrar_evento(u, A.QUEST_CRIADO, objeto=_objeto(copia))
    messages.success(request, "Cópia criada como rascunho. Edite e envie para aprovação.")
    return redirect("questionarios:detalhe", pk=copia.pk)


# ---------- US-051: aprovação (coordenação) ----------
@login_required
@require_POST
def aprovar(request, pk):
    if not request.user.pode_aprovar_questionarios:
        return _negar(request)
    q = get_object_or_404(Questionario, pk=pk, situacao=S.EM_APROVACAO)

    antes = q.get_situacao_display()
    q.situacao = S.APROVADO
    q.decidido_por = request.user
    q.decidido_em = timezone.now()
    q.motivo_devolucao = ""
    with transaction.atomic():
        q.save()
        registrar_evento(request.user, A.QUEST_APROVADO, objeto=_objeto(q),
                         alteracoes=_mudanca(antes, q.get_situacao_display()))
    messages.success(request, "Questionário aprovado. Já pode ser aplicado pelos tutores.")
    return redirect("questionarios:detalhe", pk=q.pk)


@login_required
def devolver(request, pk):
    if not request.user.pode_aprovar_questionarios:
        return _negar(request)
    q = get_object_or_404(Questionario, pk=pk, situacao=S.EM_APROVACAO)

    form = DevolucaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        antes = q.get_situacao_display()
        q.situacao = S.DEVOLVIDO
        q.motivo_devolucao = form.cleaned_data["motivo"]
        q.decidido_por = request.user
        q.decidido_em = timezone.now()
        with transaction.atomic():  # o motivo fica no questionário; o log não o repete
            q.save()
            registrar_evento(request.user, A.QUEST_DEVOLVIDO, objeto=_objeto(q),
                             alteracoes=_mudanca(antes, q.get_situacao_display()))
        messages.success(request, "Questionário devolvido ao analista.")
        return redirect("questionarios:lista")
    return render(request, "questionarios/devolver.html", {"form": form, "q": q})


@login_required
@require_POST
def encerrar(request, pk):
    if not request.user.pode_aprovar_questionarios:
        return _negar(request)
    q = get_object_or_404(Questionario, pk=pk, situacao=S.APROVADO)

    antes = q.get_situacao_display()
    q.situacao = S.ENCERRADO
    with transaction.atomic():
        q.save()
        registrar_evento(request.user, A.QUEST_ENCERRADO, objeto=_objeto(q),
                         alteracoes=_mudanca(antes, q.get_situacao_display()))
    messages.success(request, "Questionário encerrado.")
    return redirect("questionarios:detalhe", pk=q.pk)


def _alunos_do_orientador(u):
    """Alunos sob a orientação deste tutor, com a turma atual (ou None)."""
    alunos = list(Aluno.objects.filter(responsavel_pedagogico=u).order_by("nome"))
    matriculas = (
        Matricula.objects.filter(aluno__in=alunos, situacao=Matricula.Situacao.ATIVA, turma__ativa=True)
        .select_related("turma__unidade", "turma__ano_letivo", "turma__serie")
        .order_by("turma__ano_letivo__ano")
    )
    turmas = {m.aluno_id: m.turma for m in matriculas}
    return [(a, turmas.get(a.pk)) for a in alunos]


@login_required
def aplicar(request, pk):
    u = request.user
    if not u.pode_aplicar_questionarios:
        return _negar(request)
    q = get_object_or_404(Questionario, pk=pk, situacao=S.APROVADO)

    alunos = _alunos_do_orientador(u)
    permitidos = {a.pk: turma for a, turma in alunos}
    ja_receberam = set(
        AplicacaoAluno.objects.filter(aplicacao__questionario=q, aluno_id__in=permitidos)
        .values_list("aluno_id", flat=True)
    )

    form = AplicacaoForm(request.POST or None)
    marcados = set()

    if request.method == "POST":
        marcados = {int(x) for x in request.POST.getlist("alunos") if x.isdigit()}
        if marcados - permitidos.keys():
            return _negar(request)  # aluno fora da orientação
        if form.is_valid():
            if not marcados:
                messages.error(request, "Marque ao menos um aluno.")
            else:
                with transaction.atomic():
                    ap = Aplicacao.objects.create(
                        questionario=q, aplicado_por=u, prazo=form.cleaned_data["prazo"]
                    )
                    AplicacaoAluno.objects.bulk_create([
                        AplicacaoAluno(aplicacao=ap, aluno_id=a, turma=permitidos[a])
                        for a in sorted(marcados)
                    ])
                    registrar_evento(u, A.QUEST_APLICADO, objeto=f"{_objeto(q)} · {len(marcados)} aluno(s)")
                messages.success(request, f"Questionário aplicado a {len(marcados)} aluno(s).")
                return redirect("questionarios:detalhe", pk=q.pk)

    grupos = {}
    for aluno, turma in alunos:
        chave = turma.pk if turma else None
        grupo = grupos.setdefault(chave, {"turma": turma, "itens": []})
        grupo["itens"].append({
            "aluno": aluno,
            "ja_recebeu": aluno.pk in ja_receberam,
            "marcado": aluno.pk in marcados,
        })
    ordenados = sorted(grupos.values(), key=lambda g: (g["turma"] is None, str(g["turma"])))

    return render(request, "questionarios/aplicar.html", {"form": form, "q": q, "grupos": ordenados})