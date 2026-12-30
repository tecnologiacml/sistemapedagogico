from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .ficha import ordem
from .models import Nota


def media(valores):
    if not valores:
        return None
    return (sum(valores) / len(valores)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def faixa(valor):
    if valor is None:
        return ""
    if valor < 6:
        return "baixa"
    return "atencao" if valor < 7 else "boa"


def resumir(notas):
    valores = [n.valor for n in notas if n.valor is not None]
    m = media(valores)
    fontes = [n.fonte.split(":")[0] for n in notas]
    return {
        "media": m,
        "faixa": faixa(m),
        "com_nota": len(valores),
        "sem_nota": len(notas) - len(valores),
        "letras": "/".join(sorted({f[:1].upper() for f in fontes})),
        "origem": ", ".join(f"{f} ({fontes.count(f)})" for f in sorted(set(fontes))),
    }


@login_required
def por_turma(request):
    if not request.user.pode_ver_indicadores:
        raise PermissionDenied

    opcoes = list(Nota.objects.values_list("ano", "turma").distinct().order_by("-ano", "turma"))
    escolha = request.GET.get("turma", "")
    atual = next((o for o in opcoes if f"{o[0]}|{o[1]}" == escolha), None)

    contexto = {"opcoes": [(f"{a}|{t}", f"{a} · {t}") for a, t in opcoes], "escolha": escolha}
    if atual:
        notas = list(Nota.objects.filter(ano=atual[0], turma=atual[1]).select_related("disciplina"))
        grupos = {}
        for n in notas:
            grupos.setdefault(n.disciplina.nome, {}).setdefault(n.periodo, []).append(n)

        # só períodos com pelo menos uma nota
        periodos = sorted({n.periodo for n in notas if n.valor is not None}, key=ordem)
        if periodos:
            periodo = request.GET.get("periodo")
            if periodo not in periodos:
                bimestres = [p for p in periodos if "BIMESTRE" in p]
                periodo = (bimestres or periodos)[-1]

            barras = []
            for nome, g in sorted(grupos.items()):
                r = resumir(g.get(periodo, []))
                if r["media"] is not None:
                    barras.append({"nome": nome, "largura": int(r["media"] * 10), **r})

            contexto.update({
                "periodos": periodos,
                "periodo": periodo,
                "barras": barras,
                "geral": media([n.valor for n in notas
                                if n.periodo == periodo and n.valor is not None]),
                "abaixo": sum(1 for b in barras if b["faixa"] == "baixa"),
                "melhor": max(barras, key=lambda b: b["media"], default=None),
                "linhas": [(nome, [resumir(g[p]) if p in g else None for p in periodos])
                           for nome, g in sorted(grupos.items())],
            })

    return render(request, "notas/por_turma.html", contexto)