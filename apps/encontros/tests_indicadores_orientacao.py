from datetime import date

from django.test import TestCase

from apps.alunos.models import Aluno

from . import indicadores_orientacao as io
from .models import Encontro

C = Encontro.Combinados


class IndicadoresOrientacaoTests(TestCase):
    def setUp(self):
        self.a1 = self._aluno("1", "6º Ano EF", "Centro")
        self.a2 = self._aluno("2", "6º Ano EF", "Centro")
        self.chiara = self._aluno("3", "6º Ano EF", "Chiara")

    def _aluno(self, ra, serie, unidade):
        return Aluno.objects.create(nome=f"Aluno {ra}", ra=ra, serie=serie,
                                    data_nascimento=date(2012, 1, 1), unidade=unidade)

    def _enc(self, aluno, numero, comb="", presente=True, data=date(2026, 11, 10)):
        return Encontro.objects.create(aluno=aluno, numero=numero, data=data,
                                       presente=presente, combinados_anteriores=comb)

    def test_totais_e_adesao_ignoram_nao_informado(self):
        self._enc(self.a1, 1, C.PRIMEIRO)
        self._enc(self.a1, 2, C.REALIZOU)
        self._enc(self.a2, 1, C.NAO_REALIZOU)
        self._enc(self.a2, 2, "")
        g = io.calcular()["geral"]
        self.assertEqual(g["total"], 4)
        self.assertEqual(g["avaliados"], 2)
        self.assertEqual(g["taxa_realizou"], 50.0)
        self.assertEqual(g["primeiros"], 1)
        self.assertEqual(g["nao_informados"], 1)

    def test_unidade_chiara_fica_fora_do_piloto(self):
        self._enc(self.chiara, 1, C.REALIZOU)
        self.assertTrue(io.calcular()["sem_dados"])

    def test_filtro_de_periodo(self):
        self._enc(self.a1, 1, data=date(2026, 10, 1))
        self._enc(self.a1, 2, data=date(2026, 11, 20))
        r = io.calcular(de=date(2026, 11, 1))
        self.assertEqual(r["geral"]["total"], 1)

    def test_sem_avaliados_nao_divide_por_zero(self):
        self._enc(self.a1, 1, C.PRIMEIRO)
        self.assertIsNone(io.calcular()["geral"]["taxa_realizou"])

    def test_ausencia_nao_conta_como_atendimento(self):
        self._enc(self.a1, 1, presente=False)
        g = io.calcular()["geral"]
        self.assertEqual(g["atendidos"], 0)
        self.assertEqual(g["sem_atendimento"], 2)