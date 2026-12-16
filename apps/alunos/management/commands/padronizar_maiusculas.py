"""Converte para MAIÚSCULAS os textos de alunos e responsáveis que já estão no banco.

Uso:
    python manage.py padronizar_maiusculas            # só MOSTRA o que mudaria (nada é gravado)
    python manage.py padronizar_maiusculas --aplicar  # grava as alterações
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.alunos.models import Aluno, Responsavel
from apps.alunos.textos import maiusculo


class Command(BaseCommand):
    help = "Converte para MAIÚSCULAS os campos de texto de alunos e responsáveis já cadastrados."

    def add_arguments(self, parser):
        parser.add_argument(
            "--aplicar",
            action="store_true",
            help="Grava as alterações. Sem isso, o comando apenas mostra o que mudaria.",
        )

    def handle(self, *args, **opcoes):
        aplicar = opcoes["aplicar"]
        self.stdout.write(self.style.WARNING(
            "MODO REAL: gravando alterações." if aplicar else "SIMULAÇÃO: nada será gravado (use --aplicar)."
        ))

        with transaction.atomic():
            for modelo in (Aluno, Responsavel):
                total = alterados = 0
                for obj in modelo.objects.all().iterator():
                    total += 1
                    novos = {}
                    for campo in modelo.CAMPOS_MAIUSCULOS:
                        atual = getattr(obj, campo)
                        if isinstance(atual, str) and atual:
                            novo = maiusculo(atual)
                            if novo != atual:
                                novos[campo] = novo
                    if not novos:
                        continue
                    alterados += 1
                    if alterados <= 10:  # amostra
                        detalhe = "; ".join(f"{c}: {getattr(obj, c)!r} -> {v!r}" for c, v in novos.items())
                        self.stdout.write(f"  {modelo.__name__} #{obj.pk}: {detalhe}")
                    if aplicar:
                        # update() não dispara save(): não mexe em auditoria nem em outros campos
                        modelo.objects.filter(pk=obj.pk).update(**novos)
                self.stdout.write(f"{modelo.__name__}: {alterados} de {total} registros precisam de ajuste.")

        if not aplicar:
            self.stdout.write("Rode novamente com --aplicar para gravar.")