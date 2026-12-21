"""
Carrega as séries e as turmas iniciais do sistema pedagógico.

Onde colocar:
    apps/turmas/management/__init__.py                              (vazio)
    apps/turmas/management/commands/__init__.py                     (vazio)
    apps/turmas/management/commands/carregar_turmas_iniciais.py     <- este arquivo

Como rodar:
    python manage.py carregar_turmas_iniciais --dry-run   (só simula)
    python manage.py carregar_turmas_iniciais

Pode rodar mais de uma vez: não duplica (usa get_or_create / update_or_create).

Antes de rodar, confira as duas constantes abaixo (UNIDADE_NOME e ANO_LETIVO).
Precisa das migrações dos campos Serie.nivel e Turma.turno já aplicadas.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.turmas.models import AnoLetivo, Serie, Turma, Unidade

# AJUSTE: nome da unidade a que estas turmas pertencem (se já existir, é reaproveitada
# sem diferenciar maiúsculas/minúsculas) e o ano letivo.
UNIDADE_NOME = "CENTRO"
ANO_LETIVO = 2026

# Séries, na ordem em que aparecem no sistema: (nome, ordem, nível)
SERIES = [
    ("INFANTIL 2 ANOS (MATERNAL)", 1, "infantil"),
    ("INFANTIL 3 ANOS (MATERNAL)", 2, "infantil"),
    ("INFANTIL 4 ANOS (INFANTIL)", 3, "infantil"),
    ("INFANTIL 5 ANOS (PRÉ-ALFABETIZAÇÃO)", 4, "infantil"),
    ("1º ANO", 5, "fundamental"),
    ("2º ANO", 6, "fundamental"),
    ("3º ANO", 7, "fundamental"),
    ("4º ANO", 8, "fundamental"),
    ("5º ANO", 9, "fundamental"),
    ("6º ANO", 10, "fundamental"),
    ("7º ANO", 11, "fundamental"),
    ("8º ANO", 12, "fundamental"),
    ("9º ANO", 13, "fundamental"),
    ("1ª SÉRIE MÉDIO", 14, "medio"),
    ("2ª SÉRIE MÉDIO", 15, "medio"),
]

# (nome da turma, nome da série)
TURMAS = [
    ("INFANTIL - 4 ANOS - MANHÃ", "INFANTIL 4 ANOS (INFANTIL)"),
    ("INFANTIL - 4 ANOS TARDE", "INFANTIL 4 ANOS (INFANTIL)"),
    ("MATERNAL - 02 ANOS - MANHÃ", "INFANTIL 2 ANOS (MATERNAL)"),
    # No print esta turma aparece com a etapa "INFANTIL 3 ANOS"; mantive igual ao print.
    ("MATERNAL - 2 ANOS - TARDE", "INFANTIL 3 ANOS (MATERNAL)"),
    ("MATERNAL - 3 ANOS - MANHÃ", "INFANTIL 3 ANOS (MATERNAL)"),
    ("MATERNAL - 3 ANOS - TARDE", "INFANTIL 3 ANOS (MATERNAL)"),
    ("PRÉ-ALFABETIZAÇÃO - MANHÃ", "INFANTIL 5 ANOS (PRÉ-ALFABETIZAÇÃO)"),
    ("PRÉ - ALFABETIZAÇÃO - TARDE", "INFANTIL 5 ANOS (PRÉ-ALFABETIZAÇÃO)"),
    # "TURMATEST1" (8º ano) é turma de teste: não incluída de propósito.
    ("6º ANO FUNDAMENTAL", "6º ANO"),
    ("7º ANO FUNDAMENTAL", "7º ANO"),
    ("8º ANO FUNDAMENTAL", "8º ANO"),
    ("9º ANO FUNDAMENTAL", "9º ANO"),
    ("1º ANO FUNDAMENTAL - MANHÃ", "1º ANO"),
    ("1º ANO FUNDAMENTAL - TARDE", "1º ANO"),
    ("2º ANO FUNDAMENTAL - MANHÃ", "2º ANO"),
    ("2º ANO FUNDAMENTAL - TARDE", "2º ANO"),
    ("3º ANO FUNDAMENTAL - MANHÃ", "3º ANO"),
    ("3º ANO FUNDAMENTAL - TARDE", "3º ANO"),
    ("4º ANO FUNDAMENTAL - MANHÃ", "4º ANO"),
    ("4º ANO FUNDAMENTAL - TARDE", "4º ANO"),
    ("5º ANO FUNDAMENTAL - MANHÃ", "5º ANO"),
    ("5º ANO FUNDAMENTAL - TARDE", "5º ANO"),
    ("1ª SÉRIE MÉDIO", "1ª SÉRIE MÉDIO"),
    ("2ª SÉRIE MÉDIO", "2ª SÉRIE MÉDIO"),
]


class Command(BaseCommand):
    help = "Cadastra as séries e as turmas iniciais (unidade e ano letivo definidos no topo do arquivo)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Mostra o que seria criado, sem gravar.")

    @transaction.atomic
    def handle(self, *args, **opts):
        unidade = Unidade.objects.filter(nome__iexact=UNIDADE_NOME).first()
        unidade_nova = unidade is None
        if unidade_nova:
            unidade = Unidade.objects.create(nome=UNIDADE_NOME)

        ano, ano_novo = AnoLetivo.objects.get_or_create(ano=ANO_LETIVO)

        series, series_novas = {}, 0
        for nome, ordem, nivel in SERIES:
            obj, criada = Serie.objects.update_or_create(
                nome=nome, defaults={"ordem": ordem, "nivel": nivel}
            )
            series[nome] = obj
            series_novas += criada

        turmas_novas = 0
        for nome, serie_nome in TURMAS:
            _obj, criada = Turma.objects.update_or_create(
                unidade=unidade, ano_letivo=ano, nome=nome,
                defaults={
                    "serie": series[serie_nome],
                    "ativa": True,
                    # se o nome tem "TARDE", o turno é Tarde; senão, Manhã
                    "turno": Turma.Turno.TARDE if "TARDE" in nome else Turma.Turno.MANHA,
                },
            )
            turmas_novas += criada

        self.stdout.write(self.style.SUCCESS(
            f"Unidade {unidade.nome}{' (nova)' if unidade_nova else ''} | "
            f"Ano letivo {ano.ano}{' (novo)' if ano_novo else ''} | "
            f"Séries: {series_novas} novas de {len(SERIES)} | "
            f"Turmas: {turmas_novas} novas de {len(TURMAS)}"
        ))
        if opts["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write("Dry-run: nada foi gravado.")