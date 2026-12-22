from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.alunos.models import Aluno

from . import acesso_aluno
from .models import Usuario

SENHA_NOVA = "Minha#Senha2027x"


@override_settings(PERFIL_ALUNO_HABILITADO=True)
class AcessoAlunoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        P = Usuario.Perfil
        cls.admin = Usuario.objects.create_user("adm", email="a@t.local", password="x", perfil=P.ADMINISTRADOR)
        cls.orient = Usuario.objects.create_user("orient", email="o@t.local", password="x", perfil=P.ORIENTADOR)
        cls.aluno = Aluno.objects.create(
            nome="Alexya Parbhata Pereira Rosa", ra="2026010002", cpf="52998224725",
            data_nascimento=date(2008, 1, 1), unidade="Centro",
        )
        cls.outro = Aluno.objects.create(
            nome="Outro Aluno", ra="2026010003", data_nascimento=date(2008, 2, 2), unidade="Centro",
        )

    # ---- criação do acesso ----
    def test_criar_acesso_gera_conta_de_aluno_com_senha_provisoria(self):
        conta, senha = acesso_aluno.criar_acesso(self.aluno, self.admin)
        self.aluno.refresh_from_db()
        self.assertEqual(self.aluno.usuario, conta)
        self.assertEqual(conta.perfil, Usuario.Perfil.ALUNO)
        self.assertTrue(conta.precisa_trocar_senha)
        self.assertTrue(conta.check_password(senha))
        self.assertEqual(len(senha), 8)

    def test_cada_aluno_recebe_senha_diferente(self):
        _, s1 = acesso_aluno.criar_acesso(self.aluno, self.admin)
        _, s2 = acesso_aluno.criar_acesso(self.outro, self.admin)
        self.assertNotEqual(s1, s2)

    def test_nao_cria_duas_vezes_nem_sem_identificador(self):
        acesso_aluno.criar_acesso(self.aluno, self.admin)
        with self.assertRaises(acesso_aluno.ErroAcesso):
            acesso_aluno.criar_acesso(self.aluno, self.admin)
        sem_id = Aluno.objects.create(nome="Sem Id", data_nascimento=date(2008, 3, 3), unidade="Centro")
        with self.assertRaises(acesso_aluno.ErroAcesso):
            acesso_aluno.criar_acesso(sem_id, self.admin)

    @override_settings(PERFIL_ALUNO_HABILITADO=False)
    def test_desligado_nao_cria_acesso(self):
        with self.assertRaises(acesso_aluno.ErroAcesso):
            acesso_aluno.criar_acesso(self.aluno, self.admin)

    # ---- login por RA e CPF + troca obrigatória ----
    def test_entra_com_ra_ou_cpf_e_e_obrigado_a_trocar_a_senha(self):
        _, senha = acesso_aluno.criar_acesso(self.aluno, self.admin)
        for identificador in ("2026010002", "2026010002".lower(), "529.982.247-25", "52998224725"):
            self.client.logout()
            r = self.client.post(reverse("login"), {"username": identificador, "password": senha})
            self.assertEqual(r.status_code, 302, identificador)
            r = self.client.get(reverse("portal_aluno:inicio"))
            self.assertRedirects(r, reverse("usuarios:senha"))

    def test_senha_errada_nao_entra(self):
        acesso_aluno.criar_acesso(self.aluno, self.admin)
        r = self.client.post(reverse("login"), {"username": "2026010002", "password": "errada123"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_troca_de_senha_libera_a_area_do_aluno(self):
        _, senha = acesso_aluno.criar_acesso(self.aluno, self.admin)
        self.client.post(reverse("login"), {"username": "2026010002", "password": senha})
        r = self.client.post(reverse("usuarios:senha"), {
            "old_password": senha, "new_password1": SENHA_NOVA, "new_password2": SENHA_NOVA,
        })
        self.assertEqual(r.status_code, 302)
        r = self.client.get(reverse("portal_aluno:inicio"))
        self.assertContains(r, "ALEXYA")  # o cadastro grava o nome em maiúsculas

    # ---- isolamento (RNF-002 / US-048) ----
    def test_aluno_so_abre_a_propria_area(self):
        conta, senha = acesso_aluno.criar_acesso(self.aluno, self.admin)
        Usuario.objects.filter(pk=conta.pk).update(precisa_trocar_senha=False)
        self.client.post(reverse("login"), {"username": "2026010002", "password": senha})
        for nome in ("alunos:lista", "home", "usuarios:lista", "encontros:lista"):
            r = self.client.get(reverse(nome))
            self.assertRedirects(r, reverse("portal_aluno:inicio"), msg_prefix=nome, fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("portal_aluno:inicio")).status_code, 200)

    def test_equipe_nao_abre_a_area_do_aluno(self):
        self.client.force_login(self.orient)
        self.assertEqual(self.client.get(reverse("portal_aluno:inicio")).status_code, 403)

    # ---- nova senha / desativar ----
    def test_nova_senha_invalida_a_anterior(self):
        conta, antiga = acesso_aluno.criar_acesso(self.aluno, self.admin)
        self.aluno.refresh_from_db()
        _, nova = acesso_aluno.nova_senha_provisoria(self.aluno, self.admin)
        conta.refresh_from_db()
        self.assertFalse(conta.check_password(antiga))
        self.assertTrue(conta.check_password(nova))
        self.assertTrue(conta.precisa_trocar_senha)

    def test_conta_desativada_nao_entra(self):
        _, senha = acesso_aluno.criar_acesso(self.aluno, self.admin)
        self.aluno.refresh_from_db()
        acesso_aluno.definir_situacao(self.aluno, self.admin, ativo=False)
        r = self.client.post(reverse("login"), {"username": "2026010002", "password": senha})
        self.assertEqual(r.status_code, 200)

    # ---- tela de gestão ----
    def test_tela_de_acesso_so_para_quem_tem_permissao(self):
        url = reverse("usuarios:acesso_aluno", args=[self.aluno.pk])
        self.client.force_login(self.orient)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        r = self.client.post(url, {"acao": "criar"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Senha provisória de")
        self.aluno.refresh_from_db()
        self.assertIsNotNone(self.aluno.usuario_id)

    def test_contas_de_aluno_nao_aparecem_na_lista_de_usuarios(self):
        acesso_aluno.criar_acesso(self.aluno, self.admin)
        self.client.force_login(self.admin)
        r = self.client.get(reverse("usuarios:lista"))
        self.assertNotContains(r, "2026010002")
