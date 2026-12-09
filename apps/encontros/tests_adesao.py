from datetime import date

from django.test import TestCase
from django.urls import reverse

from apps.alunos.models import Aluno
from apps.usuarios.models import Usuario

from .models import Encontro

C = Encontro.Combinados


class ResumoAdesaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.orientador = Usuario.objects.create_user(
            "orient1", email="orient1@t.local", password="Senha#Forte2026x",
            perfil=Usuario.Perfil.ORIENTADOR,
        )
        cls.aluno = Aluno.objects.create(
            nome="Maria Silva", data_nascimento=date(2010, 5, 1), unidade="Centro"
        )
        valores = [C.PRIMEIRO, C.REALIZOU, C.PARCIAL, C.NAO_REALIZOU, ""]
        for n, valor in enumerate(valores, start=1):
            Encontro.objects.create(
                aluno=cls.aluno, numero=n, data=date(2026, 3, n), combinados_anteriores=valor
            )

    def test_resumo_separa_nao_informado_de_nao_realizou(self):
        self.client.force_login(self.orientador)
        r = self.client.get(reverse("encontros:aluno", args=[self.aluno.pk]))
        a = r.context["adesao"]
        self.assertEqual(a["total"], 5)
        self.assertEqual(a["realizou"], 1)
        self.assertEqual(a["parcial"], 1)
        self.assertEqual(a["nao_realizou"], 1)
        self.assertEqual(a["primeiro"], 1)
        self.assertEqual(a["nao_informado"], 1)  # RN-05: diferente de "não realizou"