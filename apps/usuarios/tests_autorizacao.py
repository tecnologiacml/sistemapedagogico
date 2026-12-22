"""US-002 · Autorização por perfil, conferida no servidor.

Critério de aceite: teste com cada perfil comprova concessão e bloqueio de operações.

EXIGE diz, para cada rota, qual funcionalidade o servidor cobra (None = qualquer pessoa logada).
O teste confere cada rota com cada perfil e FALHA se alguém criar uma rota nova sem classificá-la
aqui, para nenhuma tela nascer aberta por esquecimento. Quem tem cada funcionalidade vem de
Usuario.FUNCIONALIDADES_DO_PERFIL (a matriz de acesso da EN-07).
"""

from datetime import date

from django.test import TestCase
from django.urls import URLResolver, get_resolver, reverse

from apps.alunos.models import Aluno
from apps.importacao.models import Importacao

from .models import Usuario

P = Usuario.Perfil
SENHA = "Senha#Forte2026x"

# Rotas abertas a qualquer pessoa, mesmo sem login.
PUBLICAS = {"login", "logout", "password_reset", "password_reset_done",
            "password_reset_confirm", "password_reset_complete"}


def _modulo_questionarios(u):
    return u.pode_criar_questionarios or u.pode_aprovar_questionarios or u.pode_aplicar_questionarios


# Rotas que só aceitam POST: o teste as chama com POST, senão o 405 aparece antes da checagem de permissão.
SO_POST = {
    "questionarios:pergunta_excluir", "questionarios:enviar", "questionarios:duplicar",
    "questionarios:aprovar", "questionarios:encerrar",
}


def _admin_ou_auditor(u):
    # mesma regra da tela de histórico/auditoria (usuarios.views.AuditoriaListView)
    return u.pode_gerenciar_usuarios or u.pode_ver_auditoria


# Funcionalidade exigida por cada rota (None = qualquer pessoa logada; função = regra própria).
EXIGE = {
    "home": None,
    # Alunos: todos consultam; cadastra/edita quem edita alunos; exclui quem pode excluir.
    "alunos:lista": None,
    "alunos:detalhe": None,
    "alunos:criar": "pode_editar_alunos",
    "alunos:editar": "pode_editar_alunos",
    "alunos:excluir": "pode_excluir_alunos",
    # Turmas: todos consultam; cadastrar/editar turma e importar matrículas é de quem gerencia turmas.
    "turmas:lista": None,
    "turmas:criar": "pode_gerenciar_turmas",
    "turmas:editar": "pode_gerenciar_turmas",
    "turmas:matricular": "pode_editar_alunos",
    "turmas:importar_matriculas": "pode_gerenciar_turmas",
    "turmas:alunos_sem_turma": "pode_gerenciar_turmas",
    # Encontros: o conteúdo é pedagógico (RN-14); registrar e exportar têm permissão própria.
    "encontros:lista": "pode_ver_conteudo_pedagogico",
    "encontros:aluno": "pode_ver_conteudo_pedagogico",
    "encontros:detalhe": "pode_ver_conteudo_pedagogico",
    "encontros:criar": "pode_editar_encontros",
    "encontros:buscar_aluno": "pode_editar_encontros",
    "encontros:exportar": "pode_exportar_dados",
    "encontros:agendamentos": "pode_ver_conteudo_pedagogico",
    "encontros:agendar": "pode_agendar_encontros",
    "encontros:editar_agendamento": "pode_agendar_encontros",
    # Indicadores (US-028 e US-036): só números agregados, para quem consulta indicadores.
    "encontros:indicadores": "pode_ver_indicadores",
    "encontros:indicadores_orientacao": "pode_ver_indicadores",
    # Importações por planilha.
    "importacao:importar": "pode_importar_planilhas",
    "importacao:modelo": "pode_importar_planilhas",
    "importacao:historico": "pode_importar_planilhas",
    "importacao:previa": "pode_importar_planilhas",
    "importacao:resultado": "pode_importar_planilhas",
    "importacao:erros_csv": "pode_importar_planilhas",
    "importacao:importar_encontros": "pode_importar_planilhas",
    "importacao:previa_encontros": "pode_importar_planilhas",
    "importacao:resultado_encontros": "pode_importar_planilhas",
    "importacao:problemas_encontros_csv": "pode_importar_planilhas",
    # Usuários: só o administrador. O histórico também abre para quem pode ver a auditoria.
    "usuarios:lista": "pode_gerenciar_usuarios",
    "usuarios:criar": "pode_gerenciar_usuarios",
    "usuarios:editar": "pode_gerenciar_usuarios",
    "usuarios:excluir": "pode_gerenciar_usuarios",
    "usuarios:acesso_aluno": "pode_gerenciar_acesso_aluno",  # criar acesso / redefinir senha de aluno
    "usuarios:auditoria": _admin_ou_auditor,
    "usuarios:senha": None,  # trocar a própria senha: qualquer pessoa logada
    # Intervenções (RN-14 e RN-15): propor, autorizar e aplicar são papéis diferentes.
    "intervencoes:listar": lambda u: u.pode_ver_conteudo_pedagogico
    and (u.pode_propor_intervencoes or u.pode_autorizar_intervencoes),
    "intervencoes:nova": lambda u: u.pode_ver_conteudo_pedagogico and u.pode_propor_intervencoes,
    "intervencoes:propor": lambda u: u.pode_ver_conteudo_pedagogico and u.pode_propor_intervencoes,
    "intervencoes:fila": "pode_autorizar_intervencoes",
    "intervencoes:autorizar": "pode_autorizar_intervencoes",
    "intervencoes:devolver": "pode_autorizar_intervencoes",
    "intervencoes:minhas": "eh_tutor",
    "intervencoes:aplicar": "eh_tutor",
    # Importação do RA dos alunos.
    "importacao:importar_ra": "pode_importar_planilhas",
    "importacao:previa_ra": "pode_importar_planilhas",
    "importacao:resultado_ra": "pode_importar_planilhas",
    "importacao:problemas_ra_csv": "pode_importar_planilhas",
    # Questionários (EP-09): quem cria, aprova ou aplica entra no módulo; cada ação tem a sua regra.
    "questionarios:lista": _modulo_questionarios,
    "questionarios:detalhe": _modulo_questionarios,
    "questionarios:duplicar": _modulo_questionarios,
    "questionarios:editar": _modulo_questionarios,  # a regra fina (autor + rascunho) é conferida na view
    "questionarios:pergunta_nova": _modulo_questionarios,
    "questionarios:pergunta_editar": _modulo_questionarios,
    "questionarios:pergunta_excluir": _modulo_questionarios,
    "questionarios:enviar": _modulo_questionarios,
    "questionarios:criar": "pode_criar_questionarios",
    "questionarios:aprovar": "pode_aprovar_questionarios",
    "questionarios:devolver": "pode_aprovar_questionarios",
    "questionarios:encerrar": "pode_aprovar_questionarios",
    "questionarios:aplicar": "pode_aplicar_questionarios",
    # Portal do aluno (US-048): só a conta de aluno tem esta permissão.
    "portal_aluno:inicio": "pode_responder_questionarios",
    "portal_aluno:questionarios": "pode_responder_questionarios",
    "portal_aluno:questionario": "pode_responder_questionarios",  # responder um questionário (só os dele)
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


def foi_barrado(usuario, resposta):
    """403 em geral. A conta de aluno é desviada (302) para a própria área pelo
    AlunoSoAreaDoAlunoMiddleware, que age antes da checagem da view: isso também é barrar."""
    if resposta.status_code == 403:
        return True
    return (
        usuario.eh_aluno
        and resposta.status_code == 302
        and resposta["Location"] == reverse("portal_aluno:inicio")
    )


def deve_passar(usuario, regra):
    if regra is None:
        return True
    if callable(regra):
        return regra(usuario)
    return getattr(usuario, regra)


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

    def usuario(self, perfil, **extra):
        u = self.por_perfil[perfil]
        for campo, valor in extra.items():
            setattr(u, campo, valor)
        if extra:
            u.save()
        return u

    # ---- a tabela cobre o sistema inteiro ----
    def test_toda_rota_do_projeto_esta_classificada(self):
        nomes = {nome for nome, _ in listar_rotas()} - PUBLICAS
        self.assertEqual(nomes - set(EXIGE), set(), "rota nova sem classificação na tabela de acesso")
        self.assertEqual(set(EXIGE) - nomes, set(), "a tabela cita uma rota que não existe mais")

    def test_funcionalidades_existem_no_modelo(self):
        todas = set(Usuario.FUNCIONALIDADES) | Usuario.FUNCIONALIDADES_SO_PERFIL
        for perfil, chaves in Usuario.FUNCIONALIDADES_DO_PERFIL.items():
            todas |= chaves
        for chave in todas:
            self.assertTrue(hasattr(Usuario, chave), chave)
        # toda funcionalidade cobrada por uma rota precisa existir (nome errado = 403 para todos)
        for nome, regra in EXIGE.items():
            if isinstance(regra, str):
                self.assertTrue(hasattr(Usuario, regra), f"{nome}: {regra}")

    # ---- sem login: tela de entrada, nunca o conteúdo ----
    def test_visitante_sem_login_vai_para_a_tela_de_entrada(self):
        for nome in EXIGE:
            with self.subTest(rota=nome):
                r = self.client.get(url_de(nome))
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r["Location"].startswith(reverse("login")), r["Location"])

    # ---- com login: cada perfil passa onde deve e é barrado onde não deve ----
    def test_cada_perfil_passa_ou_e_barrado_conforme_a_tabela(self):
        for perfil, usuario in self.por_perfil.items():
            self.client.force_login(usuario)
            for nome, regra in EXIGE.items():
                with self.subTest(perfil=perfil.value, rota=nome):
                    chamar = self.client.post if nome in SO_POST else self.client.get
                    resposta = chamar(url_de(nome))
                    if deve_passar(usuario, regra):
                        self.assertNotEqual(resposta.status_code, 403, "devia ter passado")
                    else:
                        self.assertTrue(
                            foi_barrado(usuario, resposta),
                            f"devia ter sido barrado, mas veio {resposta.status_code} "
                            f"{resposta.get('Location', '')}",
                        )

    # ---- regras que não podem mudar sem ninguém perceber ----
    def test_secretaria_nao_ve_conteudo_de_encontros_rn14(self):
        self.client.force_login(self.usuario(P.SECRETARIA))
        for nome in ("encontros:lista", "encontros:aluno", "encontros:detalhe", "encontros:criar", "encontros:exportar"):
            with self.subTest(rota=nome):
                self.assertEqual(self.client.get(url_de(nome)).status_code, 403)

    def test_so_o_administrador_gerencia_usuarios(self):
        for perfil, usuario in self.por_perfil.items():
            self.assertEqual(usuario.pode_gerenciar_usuarios, perfil == P.ADMINISTRADOR, perfil.value)

    def test_perfis_adicionais_somam_as_funcionalidades(self):
        u = self.usuario(P.SECRETARIA, perfis_adicionais=[P.ORIENTADOR])
        self.client.force_login(u)
        self.assertNotEqual(self.client.get(url_de("importacao:importar")).status_code, 403)  # da secretaria
        self.assertNotEqual(self.client.get(url_de("encontros:criar")).status_code, 403)  # do orientador
        self.assertEqual(self.client.get(url_de("usuarios:lista")).status_code, 403)  # de nenhum dos dois

    # ---- o bloqueio vale no servidor, não só no botão escondido ----
    def test_gestor_nao_cadastra_aluno_nem_com_post_direto(self):
        self.client.force_login(self.usuario(P.GESTOR))
        dados = {"nome": "Intruso", "data_nascimento": "2011-02-03", "unidade": "Centro", "responsavel_opcao": "nenhum"}
        self.assertEqual(self.client.post(reverse("alunos:criar"), dados).status_code, 403)
        self.assertFalse(Aluno.objects.filter(nome="Intruso").exists())

    def test_orientador_nao_exclui_aluno_com_post_direto(self):
        self.client.force_login(self.usuario(P.ORIENTADOR))
        self.assertEqual(self.client.post(reverse("alunos:excluir", args=[self.aluno.pk])).status_code, 403)
        self.assertTrue(Aluno.objects.filter(pk=self.aluno.pk).exists())

    def test_coordenacao_nao_registra_encontro_com_post_direto(self):
        self.client.force_login(self.usuario(P.COORDENACAO))
        self.assertEqual(self.client.post(reverse("encontros:criar"), {"aluno": self.aluno.pk}).status_code, 403)

    def test_orientador_nao_importa_planilha_com_post_direto(self):
        self.client.force_login(self.usuario(P.ORIENTADOR))
        self.assertEqual(self.client.post(reverse("importacao:importar"), {}).status_code, 403)
        self.assertEqual(Importacao.objects.count(), 0)

    def test_gestor_nao_cria_usuario_nem_vira_administrador(self):
        self.client.force_login(self.usuario(P.GESTOR))
        dados = {
            "first_name": "X", "last_name": "Y", "username": "intruso", "email": "i@t.local",
            "perfil": "administrador", "password1": SENHA, "password2": SENHA,
        }
        self.assertEqual(self.client.post(reverse("usuarios:criar"), dados).status_code, 403)
        self.assertFalse(Usuario.objects.filter(username="intruso").exists())

    # ---- conta de aluno: só a própria área, a troca de senha e a saída (RNF-002 / US-048) ----
    def test_aluno_so_abre_a_propria_area(self):
        """Toda tela que não é do aluno devolve para a área dele, inclusive o início e a lista de alunos."""
        aluno = self.usuario(P.ALUNO)
        self.client.force_login(aluno)
        liberadas = {"portal_aluno:inicio", "portal_aluno:questionarios", "portal_aluno:questionario", "usuarios:senha"}
        for nome in EXIGE:
            if nome in liberadas:
                continue
            with self.subTest(rota=nome):
                r = self.client.get(url_de(nome))
                self.assertEqual(r.status_code, 302, "o aluno não pode abrir esta tela")
                self.assertEqual(r["Location"], reverse("portal_aluno:inicio"))

    def test_aluno_abre_a_area_dele_e_troca_a_senha(self):
        self.client.force_login(self.usuario(P.ALUNO))
        r = self.client.get(reverse("portal_aluno:inicio"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, self.aluno.nome)  # nada de outro aluno na tela
        self.assertEqual(self.client.get(reverse("usuarios:senha")).status_code, 200)

    def test_aluno_nao_grava_nada_com_post_direto(self):
        self.client.force_login(self.usuario(P.ALUNO))
        dados = {"nome": "Intruso", "data_nascimento": "2011-02-03", "unidade": "Centro", "responsavel_opcao": "nenhum"}
        r = self.client.post(reverse("alunos:criar"), dados)
        self.assertEqual((r.status_code, r["Location"]), (302, reverse("portal_aluno:inicio")))
        self.assertFalse(Aluno.objects.filter(nome="Intruso").exists())
        r = self.client.post(reverse("encontros:criar"), {"aluno": self.aluno.pk})
        self.assertEqual((r.status_code, r["Location"]), (302, reverse("portal_aluno:inicio")))
        self.assertEqual(self.aluno.encontros.count(), 0)

    def test_so_a_conta_so_de_aluno_fica_presa_na_area_do_aluno(self):
        """Equipe nunca é desviada para o portal do aluno."""
        for perfil in (P.ADMINISTRADOR, P.COORDENACAO, P.GESTOR, P.ORIENTADOR, P.SECRETARIA, P.ANALISTA):
            with self.subTest(perfil=perfil.value):
                self.client.force_login(self.por_perfil[perfil])
                r = self.client.get(reverse("alunos:lista"))
                self.assertEqual(r.status_code, 200)

    # ---- liberações extras abrem só o que foram feitas para abrir ----
    def test_liberacao_extra_de_importar_vale_so_para_importar(self):
        self.client.force_login(self.usuario(P.GESTOR, permissoes_extras=["pode_importar_planilhas"]))
        self.assertNotEqual(self.client.get(url_de("importacao:importar")).status_code, 403)
        self.assertEqual(self.client.get(url_de("alunos:criar")).status_code, 403)
        self.assertEqual(self.client.get(url_de("usuarios:lista")).status_code, 403)

    def test_liberacao_extra_de_exportar(self):
        coord = self.usuario(P.COORDENACAO)
        self.client.force_login(coord)
        self.assertEqual(self.client.get(reverse("encontros:exportar")).status_code, 403)
        coord.permissoes_extras = ["pode_exportar_dados"]
        coord.save()
        self.assertEqual(self.client.get(reverse("encontros:exportar")).status_code, 200)

    def test_funcionalidades_so_do_perfil_nao_viram_extra(self):
        # gerenciar usuários e ver conteúdo pedagógico (RN-14) só vêm do perfil
        self.client.force_login(self.usuario(
            P.SECRETARIA, permissoes_extras=["pode_gerenciar_usuarios", "pode_ver_conteudo_pedagogico"]
        ))
        self.assertEqual(self.client.get(url_de("usuarios:lista")).status_code, 403)
        self.assertEqual(self.client.get(url_de("encontros:lista")).status_code, 403)

    # ---- as telas só oferecem o que a pessoa pode fazer ----
    def test_botoes_seguem_a_permissao(self):
        for perfil, usuario in self.por_perfil.items():
            if not usuario.pode_ver_conteudo_pedagogico:
                continue
            with self.subTest(perfil=perfil.value):
                self.client.force_login(usuario)
                encontros = self.client.get(reverse("encontros:lista")).content.decode()
                self.assertEqual(reverse("encontros:criar") in encontros, usuario.pode_editar_encontros)
                self.assertEqual(reverse("encontros:exportar") in encontros, usuario.pode_exportar_dados)
                self.assertEqual(
                    reverse("importacao:importar_encontros") in encontros, usuario.pode_importar_planilhas
                )
        for perfil, usuario in self.por_perfil.items():
            with self.subTest(perfil=perfil.value, tela="alunos"):
                self.client.force_login(usuario)
                alunos = self.client.get(reverse("alunos:lista")).content.decode()
                self.assertEqual(reverse("alunos:criar") in alunos, usuario.pode_editar_alunos)
                self.assertEqual(reverse("importacao:importar") in alunos, usuario.pode_importar_planilhas)