from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.usuarios.models import Usuario

from .models import Aluno
from .validators import validar_cpf

CPF_OK = "52998224725"  # CPF válido de exemplo


class CpfTests(TestCase):
    def test_cpf_valido(self):
        validar_cpf(CPF_OK)
        validar_cpf("529.982.247-25")

    def test_cpf_invalido(self):
        for ruim in ["52998224724", "11111111111", "123", ""]:
            with self.assertRaises(ValidationError):
                validar_cpf(ruim)


class AlunoViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        P = Usuario.Perfil
        cls.admin = Usuario.objects.create_user("adm", email="a@t.local", password="x", perfil=P.ADMINISTRADOR)
        cls.coord = Usuario.objects.create_user("orient", email="o@t.local", password="x", perfil=P.ORIENTADOR)
        cls.prof = Usuario.objects.create_user("gestor", email="g@t.local", password="x", perfil=P.GESTOR)
        cls.aluno = Aluno.objects.create(
            nome="Maria Silva", cpf=CPF_OK, data_nascimento=date(2010, 5, 1)
        )

    def dados(self, **extra):
        d = {
            "nome": "João  Souza", "cpf": "111.444.777-35", "data_nascimento": "2011-02-03",
            "unidade": "Centro", "responsavel_opcao": "nenhum",
        }
        d.update(extra)
        return d

    def test_anonimo_vai_para_login(self):
        r = self.client.get(reverse("alunos:lista"))
        self.assertRedirects(r, f"{reverse('login')}?next={reverse('alunos:lista')}")

    def test_gestor_so_consulta(self):
        self.client.force_login(self.prof)
        self.assertEqual(self.client.get(reverse("alunos:lista")).status_code, 200)
        self.assertEqual(self.client.get(reverse("alunos:detalhe", args=[self.aluno.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("alunos:criar")).status_code, 403)
        self.assertEqual(self.client.post(reverse("alunos:criar"), self.dados()).status_code, 403)
        self.assertEqual(self.client.get(reverse("alunos:editar", args=[self.aluno.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("alunos:excluir", args=[self.aluno.pk])).status_code, 403)
        self.assertTrue(Aluno.objects.filter(pk=self.aluno.pk).exists())

    def test_orientador_cria_e_edita_mas_nao_exclui(self):
        self.client.force_login(self.coord)
        r = self.client.post(reverse("alunos:criar"), self.dados())
        self.assertRedirects(r, reverse("alunos:lista"))
        novo = Aluno.objects.get(cpf="11144477735")
        self.assertEqual(novo.nome, "JOÃO SOUZA")  # espaços normalizados e maiúsculas
        r = self.client.post(reverse("alunos:editar", args=[novo.pk]), self.dados(nome="João S."))
        self.assertRedirects(r, reverse("alunos:lista"))
        novo.refresh_from_db()
        self.assertEqual(novo.nome, "JOÃO S.")
        self.assertEqual(self.client.post(reverse("alunos:excluir", args=[novo.pk])).status_code, 403)

    def test_admin_exclui(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("alunos:excluir", args=[self.aluno.pk]))
        self.assertRedirects(r, reverse("alunos:lista"))
        self.assertFalse(Aluno.objects.exists())

    def test_cpf_invalido_e_duplicado_sao_rejeitados(self):
        self.client.force_login(self.coord)
        r = self.client.post(reverse("alunos:criar"), self.dados(cpf="123.456.789-00"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "CPF inválido")
        r = self.client.post(reverse("alunos:criar"), self.dados(cpf=CPF_OK))
        self.assertContains(r, "Já existe um aluno com este CPF")
        self.assertEqual(Aluno.objects.count(), 1)

    def test_busca_por_nome_e_cpf(self):
        self.client.force_login(self.prof)
        r = self.client.get(reverse("alunos:lista"), {"q": "maria"})
        self.assertContains(r, "MARIA SILVA")
        r = self.client.get(reverse("alunos:lista"), {"q": "529.982"})
        self.assertContains(r, "MARIA SILVA")
        r = self.client.get(reverse("alunos:lista"), {"q": "zzz"})
        self.assertContains(r, "Nenhum aluno encontrado")

    def test_edicao_mantem_proprio_cpf(self):
        self.client.force_login(self.coord)
        r = self.client.post(
            reverse("alunos:editar", args=[self.aluno.pk]),
            {
                "nome": "Maria S.", "cpf": CPF_OK, "data_nascimento": "2010-05-01",
                "unidade": "Centro", "responsavel_opcao": "nenhum",
            },
        )
        self.assertRedirects(r, reverse("alunos:lista"))

    def test_coordenacao_so_consulta(self):
        c = Usuario.objects.create_user("coordenacao", email="c@t.local", password="x", perfil=Usuario.Perfil.COORDENACAO)
        self.client.force_login(c)
        self.assertEqual(self.client.get(reverse("alunos:lista")).status_code, 200)
        self.assertEqual(self.client.get(reverse("alunos:criar")).status_code, 403)
        self.assertEqual(self.client.post(reverse("alunos:criar"), self.dados()).status_code, 403)