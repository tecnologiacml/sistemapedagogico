"""Tela de entrada com escolha: aluno(a) ou equipe da escola."""
from datetime import date

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.alunos.models import Aluno

from .models import Usuario

P = Usuario.Perfil
SENHA = "Senha-Forte-2026"


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.equipe = Usuario.objects.create_user("coord", email="coord@t.local", password=SENHA, perfil=P.COORDENACAO)
        conta = Usuario.objects.create_user("conta_aluno", email="aluno@t.local", password=SENHA, perfil=P.ALUNO)
        cls.aluno = Aluno.objects.create(
            nome="Maria Silva", ra="2026001", cpf="52998224725", data_nascimento=date(2010, 5, 1), usuario=conta,
        )

    def entrar(self, usuario, senha=SENHA, tipo=None):
        dados = {"username": usuario, "password": senha}
        if tipo:
            dados["tipo"] = tipo
        return self.client.post(reverse("login"), dados)

    def logado(self):
        return self.client.session.get("_auth_user_id")


@override_settings(PERFIL_ALUNO_HABILITADO=True)
class EntradaComEscolhaTests(_Base):
    # ---- telas ----
    def test_login_mostra_a_escolha_antes_do_formulario(self):
        r = self.client.get(reverse("login"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Sou aluno(a)")
        self.assertContains(r, "Sou da equipe da escola")
        self.assertContains(r, "?tipo=aluno")
        self.assertContains(r, "?tipo=equipe")
        self.assertNotContains(r, 'name="password"')

    def test_formulario_do_aluno_pede_ra_ou_cpf(self):
        r = self.client.get(reverse("login"), {"tipo": "aluno"})
        self.assertContains(r, "RA ou CPF")
        self.assertContains(r, 'name="password"')
        self.assertContains(r, 'name="tipo" value="aluno"')
        self.assertNotContains(r, "Sou da equipe da escola")

    def test_formulario_da_equipe_pede_usuario(self):
        r = self.client.get(reverse("login"), {"tipo": "equipe"})
        self.assertContains(r, ">Usuário</label>")
        self.assertContains(r, 'name="tipo" value="equipe"')
        self.assertContains(r, "Escolher outra entrada")

    def test_tipo_invalido_volta_para_a_escolha(self):
        r = self.client.get(reverse("login"), {"tipo": "qualquer"})
        self.assertContains(r, "Sou aluno(a)")

    def test_pagina_protegida_sem_login_cai_na_escolha(self):
        r = self.client.get(reverse("home"), follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Sou da equipe da escola")

    # ---- equipe ----
    def test_equipe_entra_pela_entrada_da_equipe(self):
        r = self.entrar("coord", tipo="equipe")
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(self.logado(), str(self.equipe.pk))

    def test_senha_errada_na_equipe(self):
        r = self.entrar("coord", senha="errada", tipo="equipe")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Usuário ou senha incorretos.")
        self.assertIsNone(self.logado())

    def test_conta_de_aluno_nao_entra_pela_equipe(self):
        r = self.entrar("2026001", tipo="equipe")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "entrada é da equipe da escola")
        self.assertIsNone(self.logado())

    # ---- aluno ----
    def test_aluno_entra_com_ra(self):
        r = self.entrar("2026001", tipo="aluno")
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(self.logado(), str(self.aluno.usuario.pk))

    def test_aluno_entra_com_cpf_com_ou_sem_pontuacao(self):
        for cpf in ("52998224725", "529.982.247-25"):
            with self.subTest(cpf=cpf):
                self.client.logout()
                r = self.entrar(cpf, tipo="aluno")
                self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
                self.assertEqual(self.logado(), str(self.aluno.usuario.pk))

    def test_depois_de_entrar_o_aluno_vai_para_a_area_dele(self):
        self.entrar("2026001", tipo="aluno")
        r = self.client.get(reverse("home"))
        self.assertRedirects(r, reverse("portal_aluno:inicio"), fetch_redirect_response=False)

    def test_senha_errada_e_ra_inexistente_dao_a_mesma_mensagem(self):
        for usuario, senha in (("2026001", "errada"), ("9999999", SENHA)):
            with self.subTest(usuario=usuario):
                r = self.entrar(usuario, senha=senha, tipo="aluno")
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, "RA, CPF ou senha incorretos.")
                self.assertIsNone(self.logado())

    def test_conta_da_equipe_nao_entra_pelo_formulario_do_aluno(self):
        r = self.entrar("coord", tipo="aluno")  # usuário e senha certos, mas na porta errada
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "RA, CPF ou senha incorretos.")
        self.assertNotContains(r, "entrada é da equipe")  # não conta que a senha estava certa
        self.assertIsNone(self.logado())

    # ---- compatibilidade ----
    def test_post_sem_tipo_continua_funcionando_para_os_dois(self):
        self.assertRedirects(self.entrar("coord"), reverse("home"), fetch_redirect_response=False)
        self.client.logout()
        self.assertRedirects(self.entrar("2026001"), reverse("home"), fetch_redirect_response=False)


class EntradaSemAcessoDeAlunoTests(_Base):
    @override_settings(PERFIL_ALUNO_HABILITADO=False)
    def test_com_o_acesso_de_alunos_desligado_a_tela_e_a_de_sempre(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, "Usuário, RA ou CPF")
        self.assertContains(r, 'name="password"')
        self.assertNotContains(r, "Sou aluno(a)")
        self.assertNotContains(r, "Escolher outra entrada")

    @override_settings(PERFIL_ALUNO_HABILITADO=False)
    def test_com_o_acesso_desligado_o_tipo_enviado_e_ignorado(self):
        r = self.entrar("coord", tipo="aluno")
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(self.logado(), str(self.equipe.pk))
