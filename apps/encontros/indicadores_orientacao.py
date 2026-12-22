"""US-036 · Indicadores de orientação (encontros, adesão e encaminhamentos).

Só números agregados (RN-14). Piloto restrito à unidade Centro (RN-16).
"Não informado" e "1º encontro" não entram na adesão (RN-05) e aparecem à parte (RN-07).
"""
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth

from apps.alunos.models import Aluno
from apps.alunos.textos import maiusculo

from .models import Encontro

C = Encontro.Combinados
UNIDADE_PILOTO = Aluno.Unidade.CENTRO


def _taxa(parte, total):
    return round(parte * 100 / total, 1) if total else None


def _agregados():
    return dict(
        total=Count("pk"),
        presentes=Count("pk", filter=Q(presente=True)),
        realizou=Count("pk", filter=Q(combinados_anteriores=C.REALIZOU)),
        parcial=Count("pk", filter=Q(combinados_anteriores=C.PARCIAL)),
        nao_realizou=Count("pk", filter=Q(combinados_anteriores=C.NAO_REALIZOU)),
        primeiros=Count("pk", filter=Q(combinados_anteriores=C.PRIMEIRO)),
        nao_informados=Count("pk", filter=Q(combinados_anteriores="")),
        encaminhados=Count("pk", filter=~Q(encaminhamento=Encontro.Encaminhamento.NAO)),
    )


def _completar(linha):
    avaliados = linha["realizou"] + linha["parcial"] + linha["nao_realizou"]
    linha["avaliados"] = avaliados
    linha["taxa_presenca"] = _taxa(linha["presentes"], linha["total"])
    linha["taxa_realizou"] = _taxa(linha["realizou"], avaliados)
    linha["taxa_parcial"] = _taxa(linha["parcial"], avaliados)
    linha["taxa_nao_realizou"] = _taxa(linha["nao_realizou"], avaliados)
    return linha


def calcular(de=None, ate=None, serie=""):
    encontros = Encontro.objects.filter(aluno__unidade=UNIDADE_PILOTO)
    alunos = Aluno.objects.filter(unidade=UNIDADE_PILOTO)
    if serie:
        # o aluno é gravado em MAIÚSCULAS e a lista de séries pode vir com outra caixa
        encontros = encontros.filter(Q(aluno__serie__iexact=serie) | Q(aluno__serie=maiusculo(serie)))
        alunos = alunos.filter(Q(serie__iexact=serie) | Q(serie=maiusculo(serie)))
    if de:
        encontros = encontros.filter(data__gte=de)
    if ate:
        encontros = encontros.filter(data__lte=ate)

    geral = _completar(encontros.aggregate(**_agregados()))
    geral["alunos"] = alunos.count()
    geral["atendidos"] = encontros.filter(presente=True).values("aluno_id").distinct().count()
    geral["sem_atendimento"] = max(geral["alunos"] - geral["atendidos"], 0)
    geral["media_por_aluno"] = (
        round(geral["presentes"] / geral["atendidos"], 1) if geral["atendidos"] else None
    )

    por_serie = []
    for l in encontros.values("aluno__serie").annotate(**_agregados()).order_by("aluno__serie"):
        l["rotulo"] = l.pop("aluno__serie") or "Série não informada"
        por_serie.append(_completar(l))

    por_mes = [
        _completar(l)
        for l in (encontros.annotate(mes=TruncMonth("data")).values("mes")
                  .annotate(**_agregados()).order_by("mes"))
    ]

    return {"geral": geral, "por_serie": por_serie, "por_mes": por_mes,
            "sem_dados": geral["total"] == 0}