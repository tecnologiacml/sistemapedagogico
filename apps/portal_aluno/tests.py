from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.alunos.models import Aluno
from apps.questionarios.models import (
    Aplicacao, AplicacaoAluno, OpcaoPergunta, Pergunta, Questionario, Resposta,
)
from apps.usuarios.models import RegistroAuditoria, Usuario

P = Usuario.Perfil


def _conta_aluno(username, nome, ra):
    conta = Usuario.objects.create_user(username, email=f"{username}@aluno.invalid", password="x", perfil=P.ALUNO)
    aluno = Aluno.objects.create(nome=nome, ra=ra, data_nascimento=date(2008, 1, 1), unidade="Centro", usuario=conta)
    return conta, aluno


class ResponderQuestionarioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.analista = Usuario.objects.create_user("ana", email="ana@t.local", password="x", perfil=P.ANALISTA)
        cls.orient = Usuario.objects.create_user("ori", email="ori@t.local", password="x", perfil=P.ORIENTADOR)
        cls.conta1, cls.aluno1 = _conta_aluno("2026010001", "Alexya Rosa", "2026010001")
        cls.conta2, cls.aluno2 = _conta_aluno("2026010002", "Outro Aluno", "2026010002")

        cls.q = Questionario.objects.create(
            titulo="Rotina de estudos", criado_por=cls.analista, situacao=Questionario.Situacao.APROVADO
        )
        cls.p_obj = Pergunta.objects.create(questionario=cls.q, ordem=1, texto="Quantas horas estuda?", obrigatoria=True)
        cls.o_a = OpcaoPergunta.objects.create(pergunta=cls.p_obj, texto="Menos de 1h", ordem=1)
        cls.o_b = OpcaoPergunta.objects.create(pergunta=cls.p_obj, texto="1h ou mais", ordem=2)
        cls.p_txt = Pergunta.objects.create(
            questionario=cls.q, ordem=2, texto="Algo a dizer?", tipo=Pergunta.Tipo.SUBJETIVA, obrigatoria=False
        )
        # opção de OUTRA pergunta, para testar adulteração
        cls.q_outro = Questionario.objects.create(
            titulo="Outro", criado_por=cls.analista, situacao=Questionario.Situacao.APROVADO
        )
        p_outra = Pergunta.objects.create(questionario=cls.q_outro, texto="Outra?")
        cls.o_alheia = OpcaoPergunta.objects.create(pergunta=p_outra, texto="x")

        cls.ap = Aplicacao.objects.create(
            questionario=cls.q, aplicado_por=cls.orient, prazo=timezone.localdate() + timedelta(days=5)
        )
        cls.d1 = AplicacaoAluno.objects.create(aplicacao=cls.ap, aluno=cls.aluno1)
        cls.d2 = AplicacaoAluno.objects.create(aplicacao=cls.ap, aluno=cls.aluno2)

    def url(self, dest):
        return reverse("portal_aluno:questionario", args=[dest.pk])

    def dados(self, **extra):
        d = {f"p_{self.p_obj.pk}": str(self.o_b.pk), f"p_{self.p_txt.pk}": "Tudo bem"}
        d.update(extra)
        return d

    # ---- lista ----
    def test_inicio_mostra_so_os_questionarios_do_proprio_aluno(self):
        outro = Questionario.objects.create(
            titulo="Só do outro aluno", criado_por=self.analista, situacao=Questionario.Situacao.APROVADO
        )
        ap2 = Aplicacao.objects.create(questionario=outro, aplicado_por=self.orient, prazo=date(2099, 1, 1))
        AplicacaoAluno.objects.create(aplicacao=ap2, aluno=self.aluno2)
        self.client.force_login(self.conta1)
        r = self.client.get(reverse("portal_aluno:inicio"))
        self.assertContains(r, "Rotina de estudos")
        self.assertNotContains(r, "Só do outro aluno")

    # ---- responder ----
    def test_aluno_responde_e_fica_registrado(self):
        self.client.force_login(self.conta1)
        r = self.client.post(self.url(self.d1), self.dados())
        self.assertRedirects(r, reverse("portal_aluno:inicio"))
        self.d1.refresh_from_db()
        self.assertEqual(self.d1.situacao, AplicacaoAluno.Situacao.RESPONDIDO)
        self.assertIsNotNone(self.d1.respondido_em)
        self.assertEqual(Resposta.objects.filter(destinatario=self.d1).count(), 2)
        self.assertEqual(Resposta.objects.get(destinatario=self.d1, pergunta=self.p_obj).opcao, self.o_b)
        # auditoria: só o número do questionário, nunca o conteúdo
        ev = RegistroAuditoria.objects.get(acao=RegistroAuditoria.Acao.QUEST_RESPONDIDO)
        self.assertEqual(ev.objeto, f"Questionário #{self.q.pk}")
        self.assertNotIn("Tudo bem", str(ev.alteracoes) + ev.objeto)

    def test_nao_responde_duas_vezes(self):
        self.client.force_login(self.conta1)
        self.client.post(self.url(self.d1), self.dados())
        self.client.post(self.url(self.d1), self.dados(**{f"p_{self.p_txt.pk}": "mudei"}))
        self.assertEqual(Resposta.objects.filter(destinatario=self.d1).count(), 2)
        self.assertEqual(Resposta.objects.get(destinatario=self.d1, pergunta=self.p_txt).texto, "Tudo bem")

    def test_pergunta_obrigatoria_em_branco_nao_grava_nada(self):
        self.client.force_login(self.conta1)
        r = self.client.post(self.url(self.d1), self.dados(**{f"p_{self.p_obj.pk}": ""}))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Responda esta pergunta.")
        self.assertEqual(Resposta.objects.count(), 0)
        self.d1.refresh_from_db()
        self.assertEqual(self.d1.situacao, AplicacaoAluno.Situacao.PENDENTE)

    def test_pergunta_opcional_pode_ficar_em_branco(self):
        self.client.force_login(self.conta1)
        self.client.post(self.url(self.d1), self.dados(**{f"p_{self.p_txt.pk}": ""}))
        self.assertEqual(Resposta.objects.filter(destinatario=self.d1).count(), 1)

    def test_alternativa_de_outra_pergunta_e_rejeitada(self):
        self.client.force_login(self.conta1)
        r = self.client.post(self.url(self.d1), self.dados(**{f"p_{self.p_obj.pk}": str(self.o_alheia.pk)}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Resposta.objects.count(), 0)

    # ---- isolamento ----
    def test_aluno_nao_abre_nem_responde_o_questionario_de_outro(self):
        self.client.force_login(self.conta1)
        self.assertEqual(self.client.get(self.url(self.d2)).status_code, 404)
        self.assertEqual(self.client.post(self.url(self.d2), self.dados()).status_code, 404)
        self.assertEqual(Resposta.objects.count(), 0)

    def test_equipe_nao_abre_a_tela_do_aluno(self):
        self.client.force_login(self.orient)
        self.assertEqual(self.client.get(self.url(self.d1)).status_code, 403)

    # ---- prazo e situação ----
    def test_prazo_vencido_nao_aceita_resposta(self):
        Aplicacao.objects.filter(pk=self.ap.pk).update(prazo=timezone.localdate() - timedelta(days=1))
        self.client.force_login(self.conta1)
        self.assertContains(self.client.get(self.url(self.d1)), "não está mais disponível")
        self.client.post(self.url(self.d1), self.dados())
        self.assertEqual(Resposta.objects.count(), 0)

    def test_questionario_encerrado_nao_aceita_resposta(self):
        Questionario.objects.filter(pk=self.q.pk).update(situacao=Questionario.Situacao.ENCERRADO)
        self.client.force_login(self.conta1)
        self.client.post(self.url(self.d1), self.dados())
        self.assertEqual(Resposta.objects.count(), 0)

    def test_aluno_ve_as_proprias_respostas_depois_de_enviar(self):
        self.client.force_login(self.conta1)
        self.client.post(self.url(self.d1), self.dados())
        r = self.client.get(self.url(self.d1))
        self.assertContains(r, "1h ou mais")
        self.assertContains(r, "Tudo bem")
        self.assertNotContains(r, "Enviar respostas")
