from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase

from .ficha import quadros_notas
from .models import Disciplina, Nota


class FichaTests(TestCase):
    def usuario(self, perfil):
        User = get_user_model()
        email = f"{perfil}@ficha.com"
        return User.objects.create(**{"email": email, User.USERNAME_FIELD: email, "perfil": perfil})

    def test_so_do_aluno_e_ausente_diferente_de_zero(self):
        autor = self.usuario("secretaria")
        d = Disciplina.objects.create(nome="Arte")
        for ra, periodo, valor in [("1", "1º BIMESTRE", 0), ("1", "2º BIMESTRE", None),
                                   ("2", "3º BIMESTRE", 9)]:
            Nota.objects.create(ra=ra, ano=2026, turma="1A", disciplina=d, periodo=periodo,
                                valor=valor, fonte="manual", responsavel=autor)
        aluno = SimpleNamespace(ra="1")
        quadros = quadros_notas(aluno, self.usuario("orientador"))
        self.assertEqual(quadros[0]["periodos"], ["1º BIMESTRE", "2º BIMESTRE"])
        html = render_to_string("notas/_ficha.html", {"quadros_notas": quadros, "object": aluno})
        self.assertIn("0,00" if "0,00" in html else "0.00", html)
        self.assertIn("não disponível", html)

    def test_perfil_sem_acesso_e_aluno_sem_ra(self):
        self.assertIsNone(quadros_notas(SimpleNamespace(ra="1"), self.usuario("aluno")))
        self.assertEqual(quadros_notas(SimpleNamespace(ra=None), self.usuario("gestor")), [])
