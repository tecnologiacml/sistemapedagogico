from django.conf import settings
from django.db import models

from apps.alunos.models import Aluno


class Questionario(models.Model):
    """Questionário para os alunos (EP-09). O analista cria, a coordenação aprova, o tutor aplica."""

    class Situacao(models.TextChoices):
        RASCUNHO = "RASCUNHO", "Rascunho"
        EM_APROVACAO = "EM_APROVACAO", "Em aprovação"
        APROVADO = "APROVADO", "Aprovado"
        DEVOLVIDO = "DEVOLVIDO", "Devolvido"
        ENCERRADO = "ENCERRADO", "Encerrado"

    titulo = models.CharField("título", max_length=200)
    descricao = models.TextField("descrição", blank=True)
    situacao = models.CharField(
        "situação", max_length=20, choices=Situacao.choices, default=Situacao.RASCUNHO, db_index=True
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="questionarios_criados"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    # decisão da coordenação
    motivo_devolucao = models.TextField("motivo da devolução", blank=True)
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="questionarios_decididos",
    )
    decidido_em = models.DateTimeField(null=True, blank=True)

    # quando é cópia de outro (nova versão)
    origem = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="copias")

    class Meta:
        db_table = "qst_questionarios"
        ordering = ["-atualizado_em"]
        verbose_name = "Questionário"
        verbose_name_plural = "Questionários"

    def __str__(self):
        return self.titulo

    @property
    def editavel(self):
        """Só rascunho e devolvido podem ser editados. Depois de aprovado, as perguntas ficam congeladas."""
        return self.situacao in (self.Situacao.RASCUNHO, self.Situacao.DEVOLVIDO)

    def problemas_para_envio(self):
        """Lista o que falta para enviar à aprovação. Vazia = pode enviar."""
        problemas = []
        perguntas = list(self.perguntas.prefetch_related("opcoes"))
        if not perguntas:
            problemas.append("Adicione ao menos uma pergunta.")
        for p in perguntas:
            if p.tipo == Pergunta.Tipo.OBJETIVA and len(p.opcoes.all()) < 2:
                problemas.append(f'A pergunta "{p.texto[:40]}" precisa de ao menos 2 alternativas.')
        return problemas


class Pergunta(models.Model):
    class Tipo(models.TextChoices):
        OBJETIVA = "OBJETIVA", "Objetiva (escolha uma alternativa)"
        SUBJETIVA = "SUBJETIVA", "Subjetiva (texto livre)"

    questionario = models.ForeignKey(Questionario, on_delete=models.CASCADE, related_name="perguntas")
    ordem = models.PositiveIntegerField(default=1)
    texto = models.CharField("pergunta", max_length=500)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.OBJETIVA)
    obrigatoria = models.BooleanField("obrigatória", default=True)

    class Meta:
        db_table = "qst_perguntas"
        ordering = ["ordem", "id"]

    def __str__(self):
        return self.texto


class OpcaoPergunta(models.Model):
    """Alternativa de uma pergunta objetiva."""

    pergunta = models.ForeignKey(Pergunta, on_delete=models.CASCADE, related_name="opcoes")
    texto = models.CharField(max_length=200)
    ordem = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "qst_opcoes"
        ordering = ["ordem", "id"]

    def __str__(self):
        return self.texto


class Aplicacao(models.Model):
    """O tutor enviando um questionário aprovado a um conjunto de alunos (US-047)."""

    questionario = models.ForeignKey(Questionario, on_delete=models.PROTECT, related_name="aplicacoes")
    aplicado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="questionarios_aplicados"
    )
    prazo = models.DateField("prazo para resposta")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "qst_aplicacoes"
        ordering = ["-criado_em"]

    @property
    def turmas_resumo(self):
        """Turmas dos alunos escolhidos, só para exibição."""
        nomes = []
        for d in self.destinatarios.all():
            if d.turma_id:
                nome = f"{d.turma.nome} · {d.turma.serie}"
                if nome not in nomes:
                    nomes.append(nome)
        return ", ".join(nomes) or "—"


class AplicacaoAluno(models.Model):
    """Um aluno destinatário de uma aplicação."""

    class Situacao(models.TextChoices):
        PENDENTE = "PENDENTE", "Pendente"
        RESPONDIDO = "RESPONDIDO", "Respondido"

    aplicacao = models.ForeignKey(Aplicacao, on_delete=models.CASCADE, related_name="destinatarios")
    aluno = models.ForeignKey(Aluno, on_delete=models.PROTECT, related_name="questionarios_recebidos")
    turma = models.ForeignKey(
        "turmas.Turma", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    situacao = models.CharField(max_length=12, choices=Situacao.choices, default=Situacao.PENDENTE)
    respondido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "qst_aplicacao_alunos"
        constraints = [
            models.UniqueConstraint(fields=["aplicacao", "aluno"], name="qst_aluno_unico_por_aplicacao"),
        ]

class Resposta(models.Model):
    """Resposta de um aluno a uma pergunta (RN-13: ligada ao aluno e autodeclarada).

    A tela do aluno responder ainda não existe (depende do EN-12). A tabela já fica pronta.
    """

    destinatario = models.ForeignKey(AplicacaoAluno, on_delete=models.CASCADE, related_name="respostas")
    pergunta = models.ForeignKey(Pergunta, on_delete=models.PROTECT, related_name="respostas")
    opcao = models.ForeignKey(OpcaoPergunta, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    texto = models.TextField(blank=True)
    respondido_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "qst_respostas"
        constraints = [
            models.UniqueConstraint(fields=["destinatario", "pergunta"], name="qst_resposta_unica_por_pergunta"),
        ]