from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Usuario(AbstractUser):
    """Usuário do sistema, com um perfil principal e, se preciso, perfis adicionais.

    Só entra no sistema quem o administrador cadastrou.

    O administrador pode:
      - atribuir um perfil principal (campo perfil);
      - atribuir perfis adicionais à mesma pessoa (campo perfis_adicionais);
      - liberar funcionalidades avulsas fora dos perfis (campo permissoes_extras).
    As funcionalidades do usuário são a soma de tudo isso.
    """

    class Perfil(models.TextChoices):
        ADMINISTRADOR = "administrador", "Administrador"
        COORDENACAO = "coordenacao", "Coordenação"
        GESTOR = "gestor", "Gestor pedagógico"
        ORIENTADOR = "orientador", "Orientador"
        SECRETARIA = "secretaria", "Secretaria escolar"
        ANALISTA = "analista", "Analista pedagógico"
        # Proposto (US-048): só funciona depois que a direção aprovar o escopo e os responsáveis
        # consentirem (EN-12). Ligue com PERFIL_ALUNO_HABILITADO=True no .env.
        ALUNO = "aluno", "Aluno"

        @classmethod
        def atribuiveis(cls):
            """Perfis que o administrador escolhe na tela de Usuários.

            Aluno nunca aparece aqui: a conta do aluno nasce do cadastro do aluno (login = RA ou CPF).
            """
            return [(v, r) for v, r in cls.choices if v != cls.ALUNO]

    # Funcionalidades que o administrador pode liberar avulsas (chave = nome da propriedade pode_*).
    # Ficam de fora de propósito: "gerenciar usuários" (só Administrador) e
    # "ver conteúdo pedagógico" (regra RN-14, definida só pelo perfil).
    FUNCIONALIDADES = {
        "pode_editar_alunos": "Cadastrar e editar alunos",
        "pode_editar_encontros": "Cadastrar e editar encontros",
        "pode_excluir_alunos": "Excluir alunos",
        "pode_importar_planilhas": "Importar planilhas",
        "pode_propor_intervencoes": "Propor e agendar intervenções",
        "pode_autorizar_intervencoes": "Autorizar ou devolver intervenções",
        "pode_ver_indicadores": "Consultar indicadores e comparações",
        "pode_exportar_dados": "Exportar dados para Excel",
        "pode_ver_auditoria": "Consultar a trilha de auditoria",
        "pode_gerenciar_turmas": "Cadastrar e editar turmas",
        "pode_criar_questionarios": "Criar e editar questionários",
        "pode_aprovar_questionarios": "Aprovar ou devolver questionários",
        "pode_aplicar_questionarios": "Aplicar questionários aos alunos",
        "pode_gerenciar_acesso_aluno": "Criar acesso e redefinir a senha de alunos",
    }

    # Funcionalidades que só o perfil concede (não podem ser liberadas como extra).
    FUNCIONALIDADES_SO_PERFIL = {"pode_gerenciar_usuarios", "pode_ver_conteudo_pedagogico", "pode_responder_questionarios"}

    # Funcionalidades de edição (usadas só para o texto de nivel_acesso).
    _EDICAO = {"pode_editar_alunos", "pode_editar_encontros", "pode_excluir_alunos",
               "pode_importar_planilhas", "pode_propor_intervencoes", "pode_autorizar_intervencoes",
               "pode_gerenciar_turmas", "pode_criar_questionarios", "pode_aprovar_questionarios",
               "pode_aplicar_questionarios", "pode_gerenciar_acesso_aluno"}

    # O que cada perfil já inclui por padrão.
    FUNCIONALIDADES_DO_PERFIL = {
        Perfil.ADMINISTRADOR: {
            "pode_editar_alunos", "pode_gerenciar_turmas", "pode_editar_encontros", "pode_excluir_alunos",
            "pode_gerenciar_usuarios", "pode_importar_planilhas", "pode_ver_conteudo_pedagogico",
            "pode_gerenciar_acesso_aluno",
        },
        Perfil.ORIENTADOR: {"pode_editar_alunos", "pode_aplicar_questionarios", "pode_editar_encontros",
                            "pode_ver_conteudo_pedagogico", "pode_ver_indicadores"},
        Perfil.COORDENACAO: {"pode_autorizar_intervencoes", "pode_aprovar_questionarios", "pode_ver_indicadores",
                             "pode_ver_conteudo_pedagogico", "pode_gerenciar_acesso_aluno"},
        Perfil.GESTOR: {"pode_ver_indicadores", "pode_ver_auditoria", "pode_ver_conteudo_pedagogico"},
        Perfil.SECRETARIA: {"pode_editar_alunos", "pode_importar_planilhas", "pode_gerenciar_turmas"},
        Perfil.ANALISTA: {"pode_propor_intervencoes", "pode_criar_questionarios", "pode_ver_indicadores",
                          "pode_exportar_dados", "pode_ver_conteudo_pedagogico"},
        Perfil.ALUNO: {"pode_responder_questionarios"},
    }

    email = models.EmailField("e-mail", unique=True)
    perfil = models.CharField(
        "perfil principal", max_length=20, choices=Perfil.choices, default=Perfil.ORIENTADOR
    )
    perfis_adicionais = models.JSONField(
        "perfis adicionais", default=list, blank=True,
        help_text="Outros perfis da mesma pessoa. As funcionalidades de todos os perfis se somam.",
    )
    permissoes_extras = models.JSONField(
        "liberações extras", default=list, blank=True,
        help_text="Funcionalidades liberadas para este usuário além do que os perfis já incluem.",
    )
    precisa_trocar_senha = models.BooleanField(
        "precisa trocar a senha", default=False,
        help_text="Marcado quando o administrador define a senha: a pessoa cria a própria no primeiro acesso.",
    )

    class Meta:
        db_table = "usuarios"
        verbose_name = "Usuário"
        verbose_name_plural = "Usuários"

    @property
    def pode_agendar_encontros(self):
        return self.perfil == self.Perfil.ORIENTADOR

    def clean(self):
        super().clean()
        validos = set(self.Perfil.values)
        if any(p not in validos for p in (self.perfis_adicionais or [])):
            raise ValidationError({"perfis_adicionais": "Perfil adicional inválido."})
        if not getattr(settings, "PERFIL_ALUNO_HABILITADO", False):
            if self.perfil == self.Perfil.ALUNO or self.Perfil.ALUNO in (self.perfis_adicionais or []):
                raise ValidationError("O perfil Aluno ainda não está habilitado.")

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        if self.is_superuser:
            self.perfil = self.Perfil.ADMINISTRADOR
        # sem repetições e sem repetir o principal
        self.perfis_adicionais = [
            p for i, p in enumerate(self.perfis_adicionais or [])
            if p != self.perfil and p not in (self.perfis_adicionais or [])[:i]
        ]
        super().save(*args, **kwargs)

    # ---- Perfis ----
    @property
    def perfis(self):
        """Conjunto de todos os perfis da pessoa (principal + adicionais)."""
        return {self.perfil, *(self.perfis_adicionais or [])}

    def tem_perfil(self, *perfis):
        """True se a pessoa tem qualquer um dos perfis informados."""
        return bool(self.perfis & {str(p) for p in perfis})

    # ---- Permissões: perfis + liberações extras (conferidas no servidor em PerfilRequiredMixin) ----
    def tem_funcionalidade(self, chave):
        for p in self.perfis:
            if chave in self.FUNCIONALIDADES_DO_PERFIL.get(p, set()):
                return True
        return chave in self.FUNCIONALIDADES and chave in (self.permissoes_extras or [])

    @property
    def pode_editar_alunos(self):
        return self.tem_funcionalidade("pode_editar_alunos")

    @property
    def pode_editar_encontros(self):
        return self.tem_funcionalidade("pode_editar_encontros")

    @property
    def pode_excluir_alunos(self):
        return self.tem_funcionalidade("pode_excluir_alunos")

    @property
    def pode_gerenciar_usuarios(self):
        return self.tem_perfil(self.Perfil.ADMINISTRADOR)

    @property
    def pode_importar_planilhas(self):
        return self.tem_funcionalidade("pode_importar_planilhas")

    @property
    def pode_propor_intervencoes(self):
        return self.tem_funcionalidade("pode_propor_intervencoes")

    @property
    def pode_autorizar_intervencoes(self):
        return self.tem_funcionalidade("pode_autorizar_intervencoes")

    def _tem_perfil_questionario(self, perfil):
        return self.perfil == perfil or perfil in (self.perfis_adicionais or [])

    @property
    def pode_criar_questionarios(self):
        return self._tem_perfil_questionario(self.Perfil.ANALISTA) and self.pode_ver_conteudo_pedagogico

    @property
    def pode_aprovar_questionarios(self):
        return self._tem_perfil_questionario(self.Perfil.COORDENACAO) and self.pode_ver_conteudo_pedagogico

    @property
    def pode_aplicar_questionarios(self):
        return self._tem_perfil_questionario(self.Perfil.ORIENTADOR) and self.pode_ver_conteudo_pedagogico
    @property
    def pode_ver_indicadores(self):
        return self.tem_funcionalidade("pode_ver_indicadores")

    @property
    def pode_exportar_dados(self):
        return self.tem_funcionalidade("pode_exportar_dados")

    @property
    def pode_ver_auditoria(self):
        return self.tem_funcionalidade("pode_ver_auditoria")

    @property
    def pode_ver_conteudo_pedagogico(self):
        """RN-14: secretaria não vê encontros, orientações, intervenções nem aspectos individuais."""
        return self.tem_funcionalidade("pode_ver_conteudo_pedagogico")

    @property
    def pode_responder_questionarios(self):
        return self.tem_funcionalidade("pode_responder_questionarios")

    @property
    def pode_gerenciar_acesso_aluno(self):
        return self.tem_funcionalidade("pode_gerenciar_acesso_aluno")

    @property
    def eh_aluno(self):
        """Conta de aluno: só enxerga a própria área (ver AlunoSoAreaDoAlunoMiddleware)."""
        return self.perfis == {self.Perfil.ALUNO.value}

    @property
    def eh_tutor(self):
        """Tutor educacional = orientador com acesso ao conteúdo pedagógico (RN-14)."""
        return self.tem_perfil(self.Perfil.ORIENTADOR) and self.pode_ver_conteudo_pedagogico

    @property
    def pode_gerenciar_turmas(self):
        return self.tem_funcionalidade("pode_gerenciar_turmas")

    @property
    def nivel_acesso(self):
        """Texto curto para telas: o que este usuário pode fazer."""
        if self.tem_perfil(self.Perfil.ADMINISTRADOR):
            return "Visualiza e edita tudo"
        todas = set()
        for p in self.perfis:
            todas |= self.FUNCIONALIDADES_DO_PERFIL.get(p, set())
        edita = bool(todas & self._EDICAO)
        extras = [c for c in (self.permissoes_extras or []) if c in self.FUNCIONALIDADES]
        base = "Visualiza e edita" if edita else "Somente visualiza"
        if extras and not edita:
            base = "Visualiza"
        return f"{base} (+{len(extras)} liberação extra)" if extras else base


class RegistroAuditoria(models.Model):
    """Quem fez o quê, e quando: contas de usuário (US-003) e operações críticas (US-042).

    Guarda os nomes em texto, para o registro continuar legível mesmo se a conta for removida.
    Nunca grave aqui conteúdo pedagógico (RNF-006): só identificadores e nomes de campos.
    """

    class Acao(models.TextChoices):
        CRIADO = "criado", "Conta criada"
        EXCLUIDO = "excluido", "Conta excluída"
        ALTERADO = "alterado", "Dados alterados"
        SENHA_REDEFINIDA = "senha_redefinida", "Senha redefinida pelo administrador"
        SENHA_ALTERADA = "senha_alterada", "Senha alterada pelo próprio usuário"
        LOGIN = "login", "Entrou no sistema"
        LOGOUT = "logout", "Saiu do sistema"
        LOGIN_FALHOU = "login_falhou", "Tentativa de entrada falhou"
        ACESSO_NEGADO = "acesso_negado", "Acesso negado"
        ALUNO_CRIADO = "aluno_criado", "Aluno cadastrado"
        ALUNO_EDITADO = "aluno_editado", "Aluno editado"
        ALUNO_EXCLUIDO = "aluno_excluido", "Aluno excluído"
        ENCONTRO_CRIADO = "encontro_criado", "Encontro registrado"
        ENCONTRO_EDITADO = "encontro_editado", "Encontro editado"
        ENCONTRO_EXCLUIDO = "encontro_excluido", "Encontro removido"
        IMPORTACAO_CONFIRMADA = "import_confirmada", "Importação confirmada"
        IMPORTACAO_CANCELADA = "import_cancelada", "Importação cancelada"
        INTERV_PROPOSTA = "interv_proposta", "Intervenção proposta"
        INTERV_AUTORIZADA = "interv_autorizada", "Intervenção autorizada"
        INTERV_DEVOLVIDA = "interv_devolvida", "Intervenção devolvida"
        INTERV_APLICACAO = "interv_aplicacao", "Aplicação de intervenção registrada"
        QUEST_CRIADO = "quest_criado", "Questionário criado"
        QUEST_ENVIADO = "quest_enviado", "Questionário enviado para aprovação"
        QUEST_APROVADO = "quest_aprovado", "Questionário aprovado"
        QUEST_DEVOLVIDO = "quest_devolvido", "Questionário devolvido"
        QUEST_ENCERRADO = "quest_encerrado", "Questionário encerrado"
        QUEST_APLICADO = "quest_aplicado", "Questionário aplicado"
        QUEST_RESPONDIDO = "quest_respondido", "Questionário respondido pelo aluno"
        EXPORTADO = "exportado", "Dados exportados"

    class Resultado(models.TextChoices):
        SUCESSO = "sucesso", "Sucesso"
        NEGADO = "negado", "Negado"

    alvo = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="auditoria_recebida",
    )
    alvo_username = models.CharField(max_length=150, blank=True, default="")
    objeto = models.CharField(max_length=200, blank=True, default="")
    feito_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="auditoria_feita",
    )
    feito_por_username = models.CharField(max_length=150, blank=True, default="")
    acao = models.CharField(max_length=20, choices=Acao.choices)
    resultado = models.CharField(max_length=10, choices=Resultado.choices, default=Resultado.SUCESSO)
    alteracoes = models.JSONField(default=list, blank=True)  # [{"campo", "antes", "depois"}]
    em = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "auditoria_usuarios"
        ordering = ["-em", "-id"]
        verbose_name = "Registro de auditoria"
        verbose_name_plural = "Registros de auditoria"

    def __str__(self):
        return f"{self.get_acao_display()} · {self.alvo_username or self.objeto} · {self.em:%d/%m/%Y %H:%M}"