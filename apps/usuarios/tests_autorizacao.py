"""US-002 · Autorização por perfil, conferida no servidor.

Critério de aceite: teste com cada perfil comprova concessão e bloqueio de operações.

MATRIZ é a tabela rota × perfil que vale hoje (proposta da EN-07). Ela é o único lugar onde se
decide "quem abre o quê"; o teste confere cada rota com cada perfil e FALHA se alguém criar uma
rota nova sem classificá-la aqui, para nenhuma tela nascer aberta por esquecimento.
"""

from datetime import date

from django.test import TestCase
from django.urls import URLResolver, get_resolver, reverse

from apps.alunos.models import Aluno
from apps.importacao.models import Importacao

from .models import Usuario

P = Usuario.Perfil
SENHA = "Senha#Forte2026x"

TODOS = {P.ADMINISTRADOR, P.COORDENACAO, P.GESTOR, P.ORIENTADOR}
ADMIN = {P.ADMINISTRADOR}
ADMIN_E_ORIENTADOR = {P.ADMINISTRADOR, P.ORIENTADOR}

# Rotas abertas a qualquer pessoa, mesmo sem login.
PUBLICAS = {"login", "logout"}

# Perfis que passam em cada rota SEM nenhuma liberação extra.
MATRIZ = {
    "home": TODOS,
    # Alunos: todos consultam; cadastra/edita admin e orientador; exclui só admin.
    "alunos:lista": TODOS,
    "alunos:detalhe": TODOS,
    "alunos:criar": ADMIN_E_ORIENTADOR,
    "alunos:editar": ADMIN_E_ORIENTADOR,
    "alunos:excluir": ADMIN,
    # Turmas: todos consultam; só o admin cadastra turma; matrícula é de quem edita alunos.
    "turmas:lista": TODOS,
    "turmas:criar": ADMIN,
    "turmas:editar": ADMIN,
    "turmas:matricular": ADMIN_E_ORIENTADOR,
    "turmas:importar_matriculas": ADMIN_E_ORIENTADOR,
    "turmas:alunos_sem_turma": ADMIN_E_ORIENTADOR,
    # Encontros: todos consultam; registra admin e orientador; exporta admin e orientador.
    "encontros:lista": TODOS,
    "encontros:aluno": TODOS,
    "encontros:detalhe": TODOS,
    "encontros:criar": ADMIN_E_ORIENTADOR,
    "encontros:buscar_aluno": ADMIN_E_ORIENTADOR,
    "encontros:exportar": ADMIN_E_ORIENTADOR,
    # Importações por planilha: só o administrador.
    "importacao:importar": ADMIN,
    "importacao:modelo": ADMIN,
    "importacao:historico": ADMIN,
    "importacao:previa": ADMIN,
    "importacao:resultado": ADMIN,
    "importacao:erros_csv": ADMIN,
    "importacao:importar_encontros": ADMIN,
    "importacao:previa_encontros": ADMIN,
    "importacao:resultado_encontros": ADMIN,
    "importacao:problemas_encontros_csv": ADMIN,
    # Usuários: só o administrador. Trocar a própria senha é de qualquer pessoa logada.
    "usuarios:lista": ADMIN,
    "usuarios:criar": ADMIN,
    "usuarios:editar": ADMIN,
    "usuarios:auditoria": ADMIN,
    "usuarios:senha": TODOS,
}


def listar_rotas(padroes=None, ns=""):
    """(nome completo, [parâmetros]) de cada rota do projeto, sem o Django Admin."""
    padroes = get_resolver().url_patterns if padroes is None else padroes
    for p in padroes:
        if isinstance(p, URLResolver):
            if p.namespace == "admin":
                continue
            yield from listar_rotas(p.url_patterns, f"{ns}{p.namespace}:" if p.namespace else ns)
        elif p.name:
            yield ns + p.name, list(getattr(p.pattern, "converters", {}))


def url_de(nome):
    params = dict(listar_rotas())[nome]
    return reverse(nome, kwargs={p: 999999 for p in params})


class AutorizacaoPorPerfilTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.por_perfil = {
            perfil: Usuario.objects.create_user(
                f"u_{perfil.value}", email=f"{perfil.value}@t.local", password=SENHA, perfil=perfil
            )
            for perfil in P
        }
        cls.aluno = Aluno.objects.create(nome="Maria Silva", data_nascimento=date(2010, 5, 1))

    # ---- a matriz cobre o sistema inteiro ----
    def test_toda_rota_do_projeto_esta_classificada(self):
        nomes = {nome for nome, _ in listar_rotas()} - PUBLICAS
        self.assertEqual(nomes - set(MATRIZ), set(), "rota nova sem classificação na MATRIZ de acesso")
        self.assertEqual(set(MATRIZ) - nomes, set(), "a MATRIZ cita uma rota que não existe mais")

    def test_funcionalidades_do_perfil_existem_no_modelo(self):
        for chave in Usuario.FUNCIONALIDADES:
            self.assertTrue(hasattr(Usuario, chave), chave)
        for perfil, chaves in Usuario.FUNCIONALIDADES_DO_PERFIL.items():
            for chave in chaves:
                self.assertTrue(hasattr(Usuario, chave), f"{perfil}: {chave}")

    # ---- sem login: tela de entrada, nunca o conteúdo ----
    def test_visitante_sem_login_vai_para_a_tela_de_entrada(self):
        for nome in MATRIZ:
            with self.subTest(rota=nome):
                r = self.client.get(url_de(nome))
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r["Location"].startswith(reverse("login")), r["Location"])

    # ---- com login: cada perfil passa onde deve e é barrado onde não deve ----
    def test_cada_perfil_passa_ou_e_barrado_conforme_a_matriz(self):
        for perfil, usuario in self.por_perfil.items():
            self.client.force_login(usuario)
            for nome, permitidos in MATRIZ.items():
                with self.subTest(perfil=perfil.value, rota=nome):
                    status = self.client.get(url_de(nome)).status_code
                    if perfil in permitidos:
                        self.assertNotEqual(status, 403, "devia ter passado")
                    else:
                        self.assertEqual(status, 403, "devia ter sido barrado")

    # ---- o bloqueio vale no servidor, não só no botão escondido ----
    def test_gestor_nao_cadastra_aluno_nem_com_post_direto(self):
        self.client.force_login(self.por_perfil[P.GESTOR])
        dados = {"nome": "Intruso", "data_nascimento": "2011-02-03", "unidade": "Centro", "responsavel_opcao": "nenhum"}
        self.assertEqual(self.client.post(reverse("alunos:criar"), dados).status_code, 403)
        self.assertFalse(Aluno.objects.filter(nome="Intruso").exists())

    def test_orientador_nao_exclui_aluno_com_post_direto(self):
        self.client.force_login(self.por_perfil[P.ORIENTADOR])
        self.assertEqual(self.client.post(reverse("alunos:excluir", args=[self.aluno.pk])).status_code, 403)
        self.assertTrue(Aluno.objects.filter(pk=self.aluno.pk).exists())

    def test_coordenacao_nao_registra_encontro_com_post_direto(self):
        self.client.force_login(self.por_perfil[P.COORDENACAO])
        self.assertEqual(self.client.post(reverse("encontros:criar"), {"aluno": self.aluno.pk}).status_code, 403)

    def test_orientador_nao_importa_planilha_com_post_direto(self):
        self.client.force_login(self.por_perfil[P.ORIENTADOR])
        self.assertEqual(self.client.post(reverse("importacao:importar"), {}).status_code, 403)
        self.assertEqual(Importacao.objects.count(), 0)

    def test_gestor_nao_cria_usuario_nem_vira_administrador(self):
        self.client.force_login(self.por_perfil[P.GESTOR])
        dados = {
            "first_name": "X", "last_name": "Y", "username": "intruso", "email": "i@t.local",
            "perfil": "administrador", "password1": SENHA, "password2": SENHA,
        }
        self.assertEqual(self.client.post(reverse("usuarios:criar"), dados).status_code, 403)
        self.assertFalse(Usuario.objects.filter(username="intruso").exists())

    # ---- liberações extras abrem só o que foram feitas para abrir ----
    def test_liberacao_extra_de_importar_vale_so_para_importar(self):
        gestor = self.por_perfil[P.GESTOR]
        gestor.permissoes_extras = ["pode_importar"]
        gestor.save()
        self.client.force_login(gestor)
        self.assertNotEqual(self.client.get(url_de("importacao:importar")).status_code, 403)
        self.assertEqual(self.client.get(url_de("alunos:criar")).status_code, 403)
        self.assertEqual(self.client.get(url_de("usuarios:lista")).status_code, 403)

    def test_liberacao_extra_de_exportar_encontros(self):
        coord = self.por_perfil[P.COORDENACAO]
        self.client.force_login(coord)
        self.assertEqual(self.client.get(reverse("encontros:exportar")).status_code, 403)
        coord.permissoes_extras = ["pode_exportar_encontros"]
        coord.save()
        r = self.client.get(reverse("encontros:exportar"))
        self.assertEqual(r.status_code, 200)

    def test_gerenciar_usuarios_nunca_e_liberavel_como_extra(self):
        coord = self.por_perfil[P.COORDENACAO]
        coord.permissoes_extras = ["pode_gerenciar_usuarios"]
        coord.save()
        self.client.force_login(coord)
        self.assertEqual(self.client.get(reverse("usuarios:lista")).status_code, 403)

    # ---- as telas só oferecem o que a pessoa pode fazer ----
    def test_botoes_seguem_a_permissao(self):
        casos = [
            (P.ADMINISTRADOR, True, True, True),
            (P.ORIENTADOR, True, False, True),
            (P.COORDENACAO, False, False, False),
        ]
        for perfil, cadastra, importa, exporta in casos:
            with self.subTest(perfil=perfil.value):
                self.client.force_login(self.por_perfil[perfil])
                alunos = self.client.get(reverse("alunos:lista"))
                self.assertEqual(reverse("alunos:criar") in alunos.content.decode(), cadastra)
                self.assertEqual(reverse("importacao:importar") in alunos.content.decode(), importa)
                encontros = self.client.get(reverse("encontros:lista")).content.decode()
                self.assertEqual(reverse("encontros:criar") in encontros, cadastra)
                self.assertEqual(reverse("encontros:exportar") in encontros, exporta)
