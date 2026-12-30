from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch
from .models import Disciplina, Nota
from .planilha import ler_csv


User = get_user_model()


def criar_usuario(login, perfil):
    email = f"{login}@x.com"
    dados = {"email": email, User.USERNAME_FIELD: email, "perfil": perfil}
    return User.objects.create(**dados)

@patch("apps.notas.views.erros_matricula", new=lambda *args: [])

class NotasTests(TestCase):
    def setUp(self):
        self.user = criar_usuario("sec", "secretaria")
        self.client.force_login(self.user)
        self.disciplina = Disciplina.objects.create(nome="Matemática")

    def lancar(self, valor, **extra):
        return self.client.post(reverse("notas:lancar"), {
            "ra": "000001", "ano": 2026, "turma": "1a", "periodo": "1",
            f"d_{self.disciplina.pk}": valor, **extra})

    def test_varias_disciplinas_de_uma_vez(self):
        self.lancar("7,5", nova_nome=["Arte"], nova_nota=["9"])
        self.assertEqual(Nota.objects.count(), 2)

    def test_um_erro_nao_grava_nada(self):
        self.lancar("7", nova_nome=["Arte"], nova_nota=["abc"])
        self.assertFalse(Nota.objects.exists())

    def test_vazio_e_diferente_de_zero(self):
        self.lancar("-")
        self.assertIsNone(Nota.objects.get().valor)
        self.lancar("0")
        self.assertEqual(Nota.objects.get().valor, 0)

    def test_nota_fora_da_escala(self):
        self.assertEqual(self.lancar("11").status_code, 200)
        self.assertFalse(Nota.objects.exists())

    def test_erros_do_csv(self):
        for celula in ["abc", "11", "NaN", "-1"]:
            self.assertTrue(ler_csv(f"RA;Arte\n1;{celula}")[2], celula)

    def test_importacao_so_grava_apos_confirmar(self):
        arquivo = SimpleUploadedFile("t.csv", "RA;MATEMÁTICA;Arte\n000001;7,8;\n".encode("cp1252"))
        r = self.client.post(reverse("notas:importar"), {
            "ano": 2026, "turma": "1a", "periodo": "1", "arquivo": arquivo})
        self.assertFalse(Nota.objects.exists())
        self.client.post(reverse("notas:importar"), {"confirmar": "", "token": r.context["token"]})
        self.assertEqual(str(Nota.objects.get().valor), "7.80")
        self.assertEqual(Disciplina.objects.filter(nome__startswith="Mat").count(), 1)

    def test_modelo_e_paginas(self):
        for nome in ["lancar", "importar"]:
            self.assertEqual(self.client.get(reverse(f"notas:{nome}")).status_code, 200)
        r = self.client.get(reverse("notas:modelo"), {"ano": "2026", "turma": "1A"})
        self.assertIn("Matemática", r.content.decode("utf-8-sig"))

    def test_sem_permissao(self):
        self.client.force_login(criar_usuario("outro", "orientador"))
        self.assertEqual(self.client.get(reverse("notas:lancar")).status_code, 403)