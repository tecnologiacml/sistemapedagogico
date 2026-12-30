from django.test import TestCase

from .validacao import erros_matricula


class ValidacaoTests(TestCase):
    def test_ra_inexistente_e_recusado(self):
        erros = erros_matricula(["NAOEXISTE", "NAOEXISTE"], 2026, "1A")
        self.assertEqual(erros, ["R.A. NAOEXISTE: aluno não cadastrado."])