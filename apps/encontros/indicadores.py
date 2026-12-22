"""US-028 · Indicadores de acompanhamento (fórmulas homologadas na EN-06).

Só números agregados: nenhum conteúdo pedagógico individual (RN-14) sai daqui.
Os indicadores mostram onde agir; não são diagnóstico automático.
"""
from collections import Counter

from django.db.models import Q

from apps.alunos.models import Aluno
from apps.alunos.textos import maiusculo

from .models import TEMAS, Encontro

C = Encontro.Combinados


def _taxa(parte, total):
    """Percentual de 0 a 100, ou None quando não há base de cálculo (evita dividir por zero)."""
    return round(parte * 100 / total, 1) if total else None


def calcular(de=None, ate=None, serie=""):
    """Calcula os 5 indicadores de acompanhamento para o período e a série escolhidos.

    Alunos e encontros recebem o mesmo filtro de série, para comparar só dados compatíveis.
    O período vale para os encontros.
    """
    alunos = Aluno.objects.all()
    encontros = Encontro.objects.all()
    if serie:
        # o aluno é gravado em MAIÚSCULAS e a lista de séries pode vir com outra caixa
        alunos = alunos.filter(Q(serie__iexact=serie) | Q(serie=maiusculo(serie)))
        encontros = encontros.filter(Q(aluno__serie__iexact=serie) | Q(aluno__serie=maiusculo(serie)))
    if de:
        encontros = encontros.filter(data__gte=de)
    if ate:
        encontros = encontros.filter(data__lte=ate)

    presentes = encontros.filter(presente=True)
    total_alunos = alunos.count()
    total_encontros = encontros.count()
    total_presentes = presentes.count()

    # 1. Cobertura: alunos com ao menos 1 encontro presente ÷ total de alunos
    atendidos = presentes.values("aluno_id").distinct().count()
    cobertura = {
        "atendidos": atendidos, "total_alunos": total_alunos,
        "sem_atendimento": max(total_alunos - atendidos, 0),
        "taxa": _taxa(atendidos, total_alunos),
    }

    # 2. Frequência: presenças ÷ encontros registrados
    frequencia = {
        "presencas": total_presentes, "ausencias": total_encontros - total_presentes,
        "total": total_encontros, "taxa": _taxa(total_presentes, total_encontros),
    }

    # 3. Cumprimento dos combinados: cada situação ÷ combinados avaliados.
    # "1º Encontro" e "não informado" não são avaliações (RN-05), por isso ficam de fora.
    contagem = {c: encontros.filter(combinados_anteriores=c).count()
                for c in (C.REALIZOU, C.PARCIAL, C.NAO_REALIZOU)}
    avaliados = sum(contagem.values())
    combinados = {
        "avaliados": avaliados,
        "itens": [
            {"rotulo": "Realizou", "qtd": contagem[C.REALIZOU], "taxa": _taxa(contagem[C.REALIZOU], avaliados),
             "cor": "success"},
            {"rotulo": "Parcialmente", "qtd": contagem[C.PARCIAL], "taxa": _taxa(contagem[C.PARCIAL], avaliados),
             "cor": "warning"},
            {"rotulo": "Não realizou", "qtd": contagem[C.NAO_REALIZOU],
             "taxa": _taxa(contagem[C.NAO_REALIZOU], avaliados), "cor": "danger"},
        ],
        "primeiros": encontros.filter(combinados_anteriores=C.PRIMEIRO).count(),
        "nao_informados": encontros.filter(combinados_anteriores="").count(),
    }

    # 4. Principais dificuldades: encontros por tema ÷ encontros com presença
    por_tema = Counter()
    for temas in presentes.values_list("temas", flat=True):
        por_tema.update({t for t in (temas or []) if t in TEMAS})  # conjunto: tema repetido conta uma vez
    dificuldades = sorted(
        ({"tema": t, "qtd": por_tema[t], "taxa": _taxa(por_tema[t], total_presentes)} for t in TEMAS),
        key=lambda i: (-i["qtd"], i["tema"]),
    )

    # 5. Encaminhamentos: alunos encaminhados ÷ alunos atendidos
    encaminhados_qs = presentes.exclude(encaminhamento=Encontro.Encaminhamento.NAO)
    encaminhados = encaminhados_qs.values("aluno_id").distinct().count()
    por_destino = [
        {"rotulo": rotulo,
         "qtd": encaminhados_qs.filter(encaminhamento=valor).values("aluno_id").distinct().count()}
        for valor, rotulo in Encontro.Encaminhamento.choices if valor != Encontro.Encaminhamento.NAO
    ]
    encaminhamentos = {
        "encaminhados": encaminhados, "atendidos": atendidos,
        "taxa": _taxa(encaminhados, atendidos), "por_destino": por_destino,
    }

    return {
        "cobertura": cobertura, "frequencia": frequencia, "combinados": combinados,
        "dificuldades": dificuldades, "encaminhamentos": encaminhamentos,
        "sem_dados": total_encontros == 0,
    }
