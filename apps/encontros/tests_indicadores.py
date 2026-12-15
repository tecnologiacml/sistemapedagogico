from datetime import date

from django.test import TestCase
from django.urls import reverse

from apps.alunos.models import Aluno
from apps.usuarios.models import Usuario

from .indicadores import calcular
from .models import Encontro

C = Encontro.Combinados
E = Encontro.Encaminhamento


class IndicadoresAcompanhamentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        P = Usuario.Perfil
        mk = lambda u, p: Usuario.objects.create_user(u, email=f"{u}@t.local", password="x", perfil=p)
        cls.gestor, cls.coord = mk("gestor", P.GESTOR), mk("coord", P.COORDENACAO)
        cls.orient, cls.analista = mk("orient", P.ORIENTADOR), mk("analista", P.ANALISTA)
        cls.secretaria = mk("secretaria", P.SECRETARIA)

        mkal = lambda n, s: Aluno.objects.create(nome=n, serie=s, data_nascimento=date(2010, 1, 1), unidade="Centro")
        cls.a1, cls.a2 = mkal("Ana", "1º Ano EF"), mkal("Bia", "1º Ano EF")
        cls.a3, cls.a4 = mkal("Caio", "2º Ano EF"), mkal("Duda", "2º Ano EF")  # Duda nunca atendida

        def enc(aluno, n, d, **kw):
            kw.setdefault("presente", True)
            return Encontro.objects.create(aluno=aluno, numero=n, data=d, **kw)

        enc(cls.a1, 1, date(2026, 3, 1), combinados_anteriores=C.PRIMEIRO, temas=["Carreira", "Bem-estar"],
            encaminhamento=E.PSICOLOGO)
        enc(cls.a1, 2, date(2026, 4, 1), combinados_anteriores=C.REALIZOU, temas=["Carreira"])
        enc(cls.a2, 1, date(2026, 3, 2), presente=False)  # ausente, sem combinados informados
        enc(cls.a3, 1, date(2026, 3, 3), combinados_anteriores=C.NAO_REALIZOU, temas=["Rotina/organização"],
            encaminhamento=E.OUTRO)
        enc(cls.a3, 2, date(2026, 5, 3), combinados_anteriores=C.PARCIAL, temas=[])

    def test_cobertura(self):
        c = calcular()["cobertura"]
        self.assertEqual((c["atendidos"], c["total_alunos"], c["sem_atendimento"]), (2, 4, 2))
        self.assertEqual(c["taxa"], 50.0)

    def test_frequencia(self):
        f = calcular()["frequencia"]
        self.assertEqual((f["presencas"], f["ausencias"], f["total"]), (4, 1, 5))
        self.assertEqual(f["taxa"], 80.0)

    def test_combinados_ignoram_primeiro_e_nao_informado(self):
        c = calcular()["combinados"]
        self.assertEqual(c["avaliados"], 3)
        self.assertEqual([i["qtd"] for i in c["itens"]], [1, 1, 1])
        self.assertEqual(c["primeiros"], 1)
        self.assertEqual(c["nao_informados"], 1)  # o ausente: não é "não realizou"

    def test_dificuldades_so_contam_encontros_com_presenca(self):
        d = {i["tema"]: i for i in calcular()["dificuldades"]}
        self.assertEqual(d["Carreira"]["qtd"], 2)
        self.assertEqual(d["Carreira"]["taxa"], 50.0)  # 2 de 4 presenças
        self.assertEqual(d["Atenção/distração"]["qtd"], 0)

    def test_encaminhamentos_contam_alunos_distintos(self):
        e = calcular()["encaminhamentos"]
        self.assertEqual((e["encaminhados"], e["atendidos"], e["taxa"]), (2, 2, 100.0))

    def test_filtro_por_serie_e_periodo(self):
        r = calcular(serie="1º Ano EF")
        self.assertEqual(r["cobertura"]["total_alunos"], 2)
        self.assertEqual(r["cobertura"]["atendidos"], 1)
        r = calcular(de=date(2026, 4, 1))
        self.assertEqual(r["frequencia"]["total"], 2)

    def test_sem_dados_nao_divide_por_zero(self):
        r = calcular(de=date(2030, 1, 1))
        self.assertTrue(r["sem_dados"])
        self.assertIsNone(r["frequencia"]["taxa"])
        self.assertIsNone(r["encaminhamentos"]["taxa"])

    def test_perfis_com_acesso(self):
        for u in (self.gestor, self.coord, self.orient, self.analista):
            self.client.force_login(u)
            r = self.client.get(reverse("encontros:indicadores"))
            self.assertEqual(r.status_code, 200, u.username)

    def test_secretaria_nao_acessa(self):
        self.client.force_login(self.secretaria)
        r = self.client.get(reverse("encontros:indicadores"))
        self.assertNotEqual(r.status_code, 200)

    def test_pagina_aplica_filtros(self):
        self.client.force_login(self.gestor)
        r = self.client.get(reverse("encontros:indicadores"), {"serie": "2º Ano EF", "de": "2026-01-01"})
        self.assertEqual(r.context["ind"]["cobertura"]["total_alunos"], 2)
