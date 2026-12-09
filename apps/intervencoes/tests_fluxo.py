"""RN-15: proposta (analista) → autorização (coordenação) → aplicação (tutor).
RN-14: a secretaria não tem acesso a nada disso."""

from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from apps.alunos.models import Aluno
from apps.usuarios.models import Usuario

from .models import Intervencao

P = Usuario.Perfil
S = Intervencao.Situacao
SENHA = "Senha#Forte2026x"


class FluxoIntervencaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def novo(nome, perfil):
            return Usuario.objects.create_user(
                nome, email=f"{nome}@t.local", password=SENHA, perfil=perfil
            )

        cls.analista = novo("analista1", P.ANALISTA)
        cls.coord = novo("coord1", P.COORDENACAO)
        cls.tutor = novo("tutor1", P.ORIENTADOR)
        cls.outro_tutor = novo("tutor2", P.ORIENTADOR)
        cls.secretaria = novo("secretaria1", P.SECRETARIA)
        cls.aluno = Aluno.objects.create(
            nome="Maria Silva", data_nascimento=date(2010, 5, 1), unidade="Centro"
        )

    def intervencao(self, situacao=S.PROPOSTA, tutor=None):
        return Intervencao.objects.create(
            estudante=self.aluno,
            tutor=tutor or self.tutor,
            analista=self.analista,
            data_prevista=date.today() + timedelta(days=7),
            descricao="Plano de estudo",
            situacao=situacao,
            unidade="Centro",
        )

    # ---- coordenação decide ----
    def test_coordenacao_autoriza(self):
        i = self.intervencao()
        self.client.force_login(self.coord)
        r = self.client.post(reverse("intervencoes:autorizar", args=[i.pk]))
        self.assertEqual(r.status_code, 302)
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.AUTORIZADA)
        self.assertEqual(i.decidido_por, self.coord)

    def test_coordenacao_devolve_com_motivo(self):
        i = self.intervencao()
        self.client.force_login(self.coord)
        self.client.post(
            reverse("intervencoes:devolver", args=[i.pk]), {"motivo": "Falta detalhar a data"}
        )
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.DEVOLVIDA)
        self.assertEqual(i.motivo_devolucao, "Falta detalhar a data")

    def test_analista_nao_autoriza_nem_com_post_direto(self):
        i = self.intervencao()
        self.client.force_login(self.analista)
        r = self.client.post(reverse("intervencoes:autorizar", args=[i.pk]))
        self.assertEqual(r.status_code, 403)
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.PROPOSTA)

    # ---- tutor só enxerga e aplica o que é dele e foi autorizado ----
    def test_tutor_ve_so_autorizadas_dele(self):
        minha = self.intervencao(S.AUTORIZADA)
        self.intervencao(S.PROPOSTA)
        self.intervencao(S.DEVOLVIDA)
        self.intervencao(S.AUTORIZADA, tutor=self.outro_tutor)
        self.client.force_login(self.tutor)
        r = self.client.get(reverse("intervencoes:minhas"))
        self.assertEqual([i.pk for i in r.context["pendentes"]], [minha.pk])
        self.assertEqual(list(r.context["registradas"]), [])

    def test_tutor_registra_aplicacao(self):
        i = self.intervencao(S.AUTORIZADA)
        self.client.force_login(self.tutor)
        r = self.client.post(
            reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": S.APLICADA}
        )
        self.assertEqual(r.status_code, 302)
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.APLICADA)

    def test_tutor_nao_aplica_intervencao_de_outro_tutor(self):
        i = self.intervencao(S.AUTORIZADA, tutor=self.outro_tutor)
        self.client.force_login(self.tutor)
        r = self.client.post(
            reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": S.APLICADA}
        )
        self.assertEqual(r.status_code, 404)
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.AUTORIZADA)

    def test_tutor_nao_aplica_intervencao_nao_autorizada(self):
        for situacao in (S.PROPOSTA, S.DEVOLVIDA):
            with self.subTest(situacao=situacao):
                i = self.intervencao(situacao)
                self.client.force_login(self.tutor)
                r = self.client.post(
                    reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": S.APLICADA}
                )
                self.assertEqual(r.status_code, 404)
                i.refresh_from_db()
                self.assertEqual(i.situacao, situacao)

    def test_tutor_nao_escolhe_situacao_invalida(self):
        i = self.intervencao(S.AUTORIZADA)
        self.client.force_login(self.tutor)
        for valor in (S.PROPOSTA, S.DEVOLVIDA, "qualquer"):
            self.client.post(reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": valor})
            i.refresh_from_db()
            self.assertEqual(i.situacao, S.AUTORIZADA, valor)

    def test_tutor_pode_reaplicar_depois_de_adiar(self):
        i = self.intervencao(S.ADIADA)
        self.client.force_login(self.tutor)
        self.client.post(reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": S.APLICADA})
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.APLICADA)

    # ---- analista vê só as próprias propostas ----
    def test_analista_ve_so_as_proprias_propostas(self):
        propria = self.intervencao()
        outro = Usuario.objects.create_user(
            "analista2", email="analista2@t.local", password=SENHA, perfil=P.ANALISTA
        )
        alheia = self.intervencao()
        alheia.analista = outro
        alheia.save()
        self.client.force_login(self.analista)
        r = self.client.get(reverse("intervencoes:listar"))
        self.assertEqual([i.pk for i in r.context["intervencoes"]], [propria.pk])

    # ---- RN-14: secretaria fora de tudo ----
    def test_secretaria_nao_acessa_nada_de_intervencoes(self):
        i = self.intervencao(S.AUTORIZADA)
        self.client.force_login(self.secretaria)
        for nome in ("intervencoes:listar", "intervencoes:minhas", "intervencoes:fila"):
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 403)
        r = self.client.post(reverse("intervencoes:aplicar", args=[i.pk]), {"situacao": S.APLICADA})
        self.assertEqual(r.status_code, 403)
        i.refresh_from_db()
        self.assertEqual(i.situacao, S.AUTORIZADA)