from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.alunos.models import Aluno

from .models import Intervencao

User = get_user_model()


class IntervencaoTests(TestCase):
    def setUp(self):
        self.analista = User.objects.create_user(
            "ana", email="ana@teste.com", password="x", perfil="analista")
        self.tutor = User.objects.create_user(
            "tutor", email="tutor@teste.com", password="x", perfil="orientador")
        self.secretaria = User.objects.create_user(
            "sec", email="sec@teste.com", password="x", perfil="secretaria")
        self.coord = User.objects.create_user(
            "coord", email="coord@teste.com", password="x", perfil="coordenacao")
        self.aluno = Aluno.objects.create(
            nome="Maria Teste", data_nascimento=date(2012, 1, 1), unidade="Centro")
        self.url = reverse("intervencoes:propor", args=[self.aluno.pk])
        self.dados = {
            "tutor": self.tutor.pk,
            "data_prevista": "2026-12-20",
            "descricao": "Reforço em matemática",
        }




    def test_escolher_aluno_leva_ao_formulario(self):
        self.client.force_login(self.analista)
        r = self.client.get(reverse("intervencoes:nova"), {"aluno": self.aluno.pk})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)

    def test_escolher_aluno_bloqueado_para_outros_perfis(self):
        for u in (self.tutor, self.secretaria, self.coord):
            self.client.force_login(u)
            r = self.client.get(reverse("intervencoes:nova"))
            self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)

    def _criar(self, **extra):
        base = dict(
            estudante=self.aluno, tutor=self.tutor, analista=self.analista,
            data_prevista=date(2026, 12, 20), descricao="x", unidade="Centro",
        )
        base.update(extra)
        return Intervencao.objects.create(**base)

    # ----- US-026 -----
    def test_analista_cria_como_proposta(self):
        self.client.force_login(self.analista)
        self.client.post(self.url, self.dados)
        i = Intervencao.objects.get()
        self.assertEqual(i.situacao, Intervencao.Situacao.PROPOSTA)
        self.assertEqual(i.analista, self.analista)
        self.assertEqual(i.unidade, "Centro")

    def test_situacao_enviada_na_requisicao_e_ignorada(self):
        self.client.force_login(self.analista)
        self.client.post(self.url, {**self.dados, "situacao": "AUTORIZADA"})
        self.assertEqual(
            Intervencao.objects.get().situacao, Intervencao.Situacao.PROPOSTA)

    def test_quem_nao_pode_propor_volta_ao_inicio(self):
        for u in (self.tutor, self.secretaria, self.coord):
            self.client.force_login(u)
            r = self.client.post(self.url, self.dados)
            self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(Intervencao.objects.count(), 0)

    def test_secretaria_nao_lista_intervencoes(self):
        self.client.force_login(self.secretaria)
        r = self.client.get(reverse("intervencoes:listar"))
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)

    def test_sem_login_vai_para_o_login(self):
        for url in (
            self.url,
            reverse("intervencoes:listar"),
            reverse("intervencoes:fila"),
        ):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn("login", r.url)
        self.assertEqual(Intervencao.objects.count(), 0)

    def test_filtro_por_situacao(self):
        self._criar()
        self._criar(situacao=Intervencao.Situacao.AUTORIZADA)
        self.client.force_login(self.analista)
        r = self.client.get(reverse("intervencoes:listar"), {"situacao": "PROPOSTA"})
        self.assertEqual(len(r.context["intervencoes"]), 1)

    def test_filtro_por_tutor(self):
        outro = User.objects.create_user(
            "tutor2", email="t2@teste.com", password="x", perfil="orientador")
        self._criar()
        self._criar(tutor=outro)
        self.client.force_login(self.analista)
        r = self.client.get(reverse("intervencoes:listar"), {"tutor": outro.pk})
        self.assertEqual(len(r.context["intervencoes"]), 1)

    # ----- US-052 -----
    def test_coordenacao_autoriza(self):
        i = self._criar()
        self.client.force_login(self.coord)
        r = self.client.post(reverse("intervencoes:autorizar", args=[i.pk]))
        self.assertEqual(r.status_code, 302)
        i.refresh_from_db()
        self.assertEqual(i.situacao, Intervencao.Situacao.AUTORIZADA)
        self.assertEqual(i.decidido_por, self.coord)
        self.assertIsNotNone(i.decidido_em)

    def test_devolucao_exige_justificativa(self):
        i = self._criar()
        self.client.force_login(self.coord)
        self.client.post(reverse("intervencoes:devolver", args=[i.pk]), {"motivo": ""})
        i.refresh_from_db()
        self.assertEqual(i.situacao, Intervencao.Situacao.PROPOSTA)

    def test_devolucao_registra_motivo(self):
        i = self._criar()
        self.client.force_login(self.coord)
        self.client.post(
            reverse("intervencoes:devolver", args=[i.pk]),
            {"motivo": "Falta detalhar a meta"})
        i.refresh_from_db()
        self.assertEqual(i.situacao, Intervencao.Situacao.DEVOLVIDA)
        self.assertEqual(i.motivo_devolucao, "Falta detalhar a meta")

    def test_analista_tutor_e_secretaria_nao_decidem(self):
        i = self._criar()
        for u in (self.analista, self.tutor, self.secretaria):
            self.client.force_login(u)
            r = self.client.post(reverse("intervencoes:autorizar", args=[i.pk]))
            self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        i.refresh_from_db()
        self.assertEqual(i.situacao, Intervencao.Situacao.PROPOSTA)

    def test_nao_decide_duas_vezes(self):
        i = self._criar(situacao=Intervencao.Situacao.AUTORIZADA)
        self.client.force_login(self.coord)
        r = self.client.post(reverse("intervencoes:autorizar", args=[i.pk]))
        self.assertEqual(r.status_code, 404)

    def test_fila_mostra_so_propostas(self):
        self._criar()
        self._criar(situacao=Intervencao.Situacao.AUTORIZADA)
        self.client.force_login(self.coord)
        r = self.client.get(reverse("intervencoes:fila"))
        self.assertEqual(len(r.context["intervencoes"]), 1)