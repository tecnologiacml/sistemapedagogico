from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.encontros.models import Agendamento
from apps.questionarios.models import AplicacaoAluno, OpcaoPergunta, Pergunta, Questionario, Resposta
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import PerfilRequiredMixin
from apps.usuarios.models import RegistroAuditoria

LIMITE_TEXTO = 2000


def _aluno_da_conta(user):
    try:
        return user.aluno
    except ObjectDoesNotExist:
        return None


def _disponivel(dest, hoje=None):
    """Dá para responder? Só pendente, de questionário aprovado e dentro do prazo."""
    hoje = hoje or timezone.localdate()
    return (
        dest.situacao == AplicacaoAluno.Situacao.PENDENTE
        and dest.aplicacao.questionario.situacao == Questionario.Situacao.APROVADO
        and dest.aplicacao.prazo >= hoje
    )


def _listas(user):
    """Questionários do aluno logado, separados por situação."""
    aluno = _aluno_da_conta(user)
    itens = []
    if aluno:
        hoje = timezone.localdate()
        destinos = (
            AplicacaoAluno.objects.filter(aluno=aluno)
            .select_related("aplicacao__questionario")
            .order_by("aplicacao__prazo", "-id")
        )
        for d in destinos:
            respondido = d.situacao == AplicacaoAluno.Situacao.RESPONDIDO
            disponivel = _disponivel(d, hoje)
            itens.append({
                "id": d.pk,
                "titulo": d.aplicacao.questionario.titulo,
                "prazo": d.aplicacao.prazo,
                "respondido_em": d.respondido_em,
                "respondido": respondido,
                "pode_responder": disponivel,
                "vencido": not respondido and not disponivel,
            })
    return {
        "aluno": aluno,
        "pendentes": [i for i in itens if i["pode_responder"]],
        "vencidos": [i for i in itens if i["vencido"]],
        "respondidos": [i for i in itens if i["respondido"]],
    }


def _reunioes(user):
    """Encontros online do próprio aluno que ainda não terminaram."""
    aluno = _aluno_da_conta(user)
    if not aluno:
        return []
    agora = timezone.now()
    recentes = Agendamento.objects.filter(
        aluno=aluno, cancelado=False, inicio__gte=agora - timedelta(days=1)
    ).order_by("inicio")
    return [a for a in recentes if a.inicio + timedelta(minutes=a.duracao_min) >= agora]


class InicioAlunoView(PerfilRequiredMixin, TemplateView):
    """Tela inicial do aluno. Mostra só o que é dele (RNF-004)."""

    permissao = "pode_responder_questionarios"
    template_name = "portal_aluno/inicio.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(_listas(self.request.user))
        ctx["reunioes"] = _reunioes(self.request.user)
        return ctx


class QuestionariosAlunoView(InicioAlunoView):
    """Lista completa: pendentes, respondidos e vencidos."""

    template_name = "portal_aluno/lista_questionarios.html"


class QuestionarioAlunoView(PerfilRequiredMixin, View):
    """US-048: o aluno responde ao questionário que recebeu. Só enxerga os questionários dele.

    A resposta fica ligada ao aluno e identificada como autodeclarada (RN-13). Depois de enviada,
    não muda. O log de auditoria guarda só o número do questionário, nunca o conteúdo (RNF-006).
    """

    permissao = "pode_responder_questionarios"

    def _destinatario(self, request, pk):
        aluno = _aluno_da_conta(request.user)
        if aluno is None:
            raise Http404
        try:
            return AplicacaoAluno.objects.select_related("aplicacao__questionario").get(pk=pk, aluno=aluno)
        except AplicacaoAluno.DoesNotExist:
            raise Http404  # de outro aluno ou inexistente: mesma resposta, sem dar pista

    def _perguntas(self, dest):
        return list(dest.aplicacao.questionario.perguntas.prefetch_related("opcoes"))

    def _contexto(self, dest, perguntas, **extra):
        return {"dest": dest, "q": dest.aplicacao.questionario, "perguntas": perguntas, **extra}

    def get(self, request, pk):
        dest = self._destinatario(request, pk)
        perguntas = self._perguntas(dest)
        if dest.situacao == AplicacaoAluno.Situacao.RESPONDIDO:
            respostas = {r.pergunta_id: r for r in dest.respostas.select_related("opcao")}
            for p in perguntas:
                r = respostas.get(p.pk)
                p.resposta_texto = (r.opcao.texto if r and r.opcao else (r.texto if r else "")) or ""
            return render(request, "portal_aluno/questionario.html", self._contexto(dest, perguntas, modo="lido"))
        if not _disponivel(dest):
            return render(request, "portal_aluno/questionario.html", self._contexto(dest, perguntas, modo="indisponivel"))
        return render(request, "portal_aluno/questionario.html",
                      self._contexto(dest, perguntas, modo="responder", valores={}, erros={}))

    def post(self, request, pk):
        dest = self._destinatario(request, pk)
        perguntas = self._perguntas(dest)
        if not _disponivel(dest):
            messages.error(request, "Este questionário não está mais disponível para resposta.")
            return redirect("portal_aluno:inicio")

        valores, erros, a_gravar = {}, {}, []
        for p in perguntas:
            chave = f"p_{p.pk}"
            bruto = (request.POST.get(chave) or "").strip()
            valores[p.pk] = bruto
            if not bruto:
                if p.obrigatoria:
                    erros[p.pk] = "Responda esta pergunta."
                continue
            if p.tipo == Pergunta.Tipo.OBJETIVA:
                opcao = next((o for o in p.opcoes.all() if str(o.pk) == bruto), None)
                if opcao is None:  # alternativa que não é desta pergunta
                    erros[p.pk] = "Escolha uma das alternativas."
                else:
                    a_gravar.append(Resposta(destinatario=dest, pergunta=p, opcao=opcao))
            else:
                if len(bruto) > LIMITE_TEXTO:
                    erros[p.pk] = f"Use no máximo {LIMITE_TEXTO} caracteres."
                else:
                    a_gravar.append(Resposta(destinatario=dest, pergunta=p, texto=bruto))

        if erros:
            return render(request, "portal_aluno/questionario.html",
                          self._contexto(dest, perguntas, modo="responder", valores=valores, erros=erros))

        with transaction.atomic():
            atual = AplicacaoAluno.objects.select_for_update().get(pk=dest.pk)
            if atual.situacao != AplicacaoAluno.Situacao.PENDENTE:  # clique duplo / duas abas
                messages.info(request, "Este questionário já foi respondido.")
                return redirect("portal_aluno:inicio")
            Resposta.objects.bulk_create(a_gravar)
            atual.situacao = AplicacaoAluno.Situacao.RESPONDIDO
            atual.respondido_em = timezone.now()
            atual.save(update_fields=["situacao", "respondido_em"])
            registrar_evento(
                request.user, RegistroAuditoria.Acao.QUEST_RESPONDIDO,
                objeto=f"Questionário #{dest.aplicacao.questionario_id}",
            )
        messages.success(request, "Respostas enviadas. Obrigado!")
        return redirect("portal_aluno:inicio")
