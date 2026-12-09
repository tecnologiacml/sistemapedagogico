from django.conf import settings
from django.db import models

from apps.alunos.models import Aluno


class Intervencao(models.Model):
    """Intervenção pedagógica (US-026 proposta, US-052 autorização).

    Toda intervenção nasce como PROPOSTA. A autorização é da coordenação
    e a aplicação é do tutor (US-053).
    """

    class Situacao(models.TextChoices):
        PROPOSTA = "PROPOSTA", "Proposta"
        AUTORIZADA = "AUTORIZADA", "Autorizada"
        DEVOLVIDA = "DEVOLVIDA", "Devolvida"
        APLICADA = "APLICADA", "Aplicada"
        ADIADA = "ADIADA", "Adiada"
        NAO_REALIZADA = "NAO_REALIZADA", "Não realizada"

    estudante = models.ForeignKey(
        Aluno, on_delete=models.PROTECT, related_name="intervencoes"
    )
    tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="tutor responsável",
        on_delete=models.PROTECT,
        related_name="intervencoes_como_tutor",
    )
    analista = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="proposta por",
        on_delete=models.PROTECT,
        related_name="intervencoes_propostas",
    )
    data_prevista = models.DateField("data prevista")
    descricao = models.TextField("descrição")
    situacao = models.CharField(
        "situação",
        max_length=20,
        choices=Situacao.choices,
        default=Situacao.PROPOSTA,
        db_index=True,
    )
    # RN-16: a unidade é atributo da intervenção desde a Release 1
    unidade = models.CharField(max_length=20, choices=Aluno.Unidade.choices)
    criado_em = models.DateTimeField(auto_now_add=True)

    # US-052: decisão da coordenação
    motivo_devolucao = models.TextField("motivo da devolução", blank=True)
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="decidido por",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="intervencoes_decididas",
    )
    decidido_em = models.DateTimeField("decidido em", null=True, blank=True)

    class Meta:
        db_table = "intervencoes"
        ordering = ["-criado_em"]
        verbose_name = "Intervenção"
        verbose_name_plural = "Intervenções"

    def __str__(self):
        return f"{self.estudante} · {self.get_situacao_display()}"