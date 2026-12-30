from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import pre_save
from django.dispatch import receiver


class Disciplina(models.Model):
    nome = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class ModeloTurma(models.Model):
    ano = models.PositiveSmallIntegerField()
    turma = models.CharField(max_length=40)
    disciplinas = models.ManyToManyField(Disciplina)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["ano", "turma"], name="modelo_unico")]

    def __str__(self):
        return f"{self.turma} ({self.ano})"


class Nota(models.Model):


    ra = models.CharField("R.A.", max_length=20)
    ano = models.PositiveSmallIntegerField()
    turma = models.CharField(max_length=40)
    disciplina = models.ForeignKey(Disciplina, on_delete=models.PROTECT)
    periodo = models.CharField("Período", max_length=30)
    valor = models.DecimalField(
        "nota (vazio = não disponível)", max_digits=4, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(10)],
    )
    fonte = models.CharField(max_length=120)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["ra", "ano", "turma", "disciplina", "periodo"], name="nota_unica")]

class Professor(models.Model):
    disciplina = models.ForeignKey(Disciplina, on_delete=models.PROTECT, related_name="professores")
    nome = models.CharField(max_length=120)
    ano = models.PositiveSmallIntegerField()
    turma = models.CharField(max_length=40, blank=True)
    inicio = models.DateField(auto_now_add=True)
    fim = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-ano", "turma", "-id"]



class HistoricoNota(models.Model):
    nota = models.ForeignKey(Nota, on_delete=models.PROTECT, related_name="historico")
    valor_antigo = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    valor_novo = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    fonte = models.CharField(max_length=120)
    alterado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-em", "-id"]


@receiver(pre_save, sender=Nota)
def guardar_historico(sender, instance, **kwargs):
    """Vale para qualquer alteração: tela de edição, lançamento ou importação."""
    antiga = sender.objects.filter(pk=instance.pk).first() if instance.pk else None
    if antiga and antiga.valor != instance.valor:
        HistoricoNota.objects.create(
            nota=antiga, valor_antigo=antiga.valor, valor_novo=instance.valor,
            fonte=instance.fonte, alterado_por=instance.responsavel)