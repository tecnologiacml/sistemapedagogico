from datetime import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import RegistroAuditoria, Usuario

Perfil = Usuario.Perfil


def criar_usuario(perfil):
    return Usuario.objects.create_user(
        username=f"u_{perfil}", email=f"{perfil}@teste.com",
        password="Senha-forte-123", perfil=perfil,
    )


class AuditoriaAcessoTests(TestCase):
    def setUp(self):
        self.url = reverse("usuarios:auditoria")

    def test_administrador_e_gestor_consultam(self):
        for perfil in (Perfil.ADMINISTRADOR, Perfil.GESTOR):
            with self.subTest(perfil=perfil):
                self.client.force_login(criar_usuario(perfil))
                self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_demais_perfis_recebem_403(self):
        for perfil in (Perfil.ORIENTADOR, Perfil.SECRETARIA, Perfil.COORDENACAO, Perfil.ANALISTA):
            with self.subTest(perfil=perfil):
                self.client.force_login(criar_usuario(perfil))
                self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_sem_login_vai_para_a_entrada(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_acesso_negado_fica_registrado(self):
        orientador = criar_usuario(Perfil.ORIENTADOR)
        self.client.force_login(orientador)
        self.client.get(self.url)
        self.assertTrue(RegistroAuditoria.objects.filter(
            acao=RegistroAuditoria.Acao.ACESSO_NEGADO,
            resultado=RegistroAuditoria.Resultado.NEGADO,
            feito_por=orientador,
        ).exists())

    def test_menu_mostra_auditoria_so_para_quem_pode(self):
        self.client.force_login(criar_usuario(Perfil.GESTOR))
        self.assertContains(self.client.get(reverse("home")), self.url)
        self.client.force_login(criar_usuario(Perfil.ORIENTADOR))
        self.assertNotContains(self.client.get(reverse("home")), self.url)


class AuditoriaFiltrosTests(TestCase):
    def setUp(self):
        self.url = reverse("usuarios:auditoria")
        self.client.force_login(criar_usuario(Perfil.GESTOR))
        self.antigo = RegistroAuditoria.objects.create(
            acao=RegistroAuditoria.Acao.LOGIN, feito_por_username="ana",
            em=timezone.make_aware(datetime(2026, 1, 10, 12, 0)),
        )
        self.recente = RegistroAuditoria.objects.create(
            acao=RegistroAuditoria.Acao.LOGOUT, feito_por_username="ana",
            em=timezone.make_aware(datetime(2026, 12, 10, 12, 0)),
        )

    def _lista(self, **params):
        return list(self.client.get(self.url, params).context["object_list"])

    def test_filtro_por_periodo(self):
        lista = self._lista(data_de="2026-12-01")
        self.assertIn(self.recente, lista)
        self.assertNotIn(self.antigo, lista)
        lista = self._lista(data_ate="2026-06-30")
        self.assertIn(self.antigo, lista)
        self.assertNotIn(self.recente, lista)

    def test_filtro_por_evento(self):
        lista = self._lista(acao=RegistroAuditoria.Acao.LOGOUT)
        self.assertIn(self.recente, lista)
        self.assertNotIn(self.antigo, lista)

    def test_data_invalida_nao_quebra(self):
        self.assertEqual(self.client.get(self.url, {"data_de": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(self.url, {"data_ate": "2026-13-45"}).status_code, 200)