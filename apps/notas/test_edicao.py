from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Disciplina, Nota


class EdicaoTests(TestCase):
    def usuario(self, perfil):
        User = get_user_model()
        email = f"{perfil}@edicao.com"
        return User.objects.create(**{"email": email, User.USERNAME_FIELD: email, "perfil": perfil})

    def setUp(self):
        self.autor = self.usuario("secretaria")
        self.nota = Nota.objects.create(
            ra="1", ano=2026, turma="1A", periodo="1º BIMESTRE", valor=5, fonte="manual",
            disciplina=Disciplina.objects.create(nome="Arte"), responsavel=self.autor)
        self.url = reverse("notas:editar_nota", args=[self.nota.pk])

    def test_edita_e_guarda_historico(self):
        self.client.force_login(self.autor)
        for valor in ["8,5", "8,5", "-", "99"]:
            self.client.post(self.url, {"valor": valor})
        self.nota.refresh_from_db()
        self.assertIsNone(self.nota.valor)
        self.assertEqual(self.nota.historico.count(), 2)
        self.assertContains(self.client.get(self.url), "edição manual")

    def test_outro_perfil_nao_edita(self):
        self.client.force_login(self.usuario("orientador"))
        self.assertEqual(self.client.post(self.url, {"valor": "10"}).status_code, 403)
        self.nota.refresh_from_db()
        self.assertEqual(self.nota.valor, 5)
