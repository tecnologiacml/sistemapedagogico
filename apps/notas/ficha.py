from .models import Nota

# Quem pode CONSULTAR as notas na ficha (confirme com a matriz do EN-07).
PERFIS_QUE_VEEM_NOTAS = ("secretaria", "orientador", "coordenacao", "analista", "gestor")

ORDEM = ["1º BIMESTRE", "2º BIMESTRE", "1º SEMESTRE REC", "3º BIMESTRE",
         "4º BIMESTRE", "2º SEMESTRE REC", "RECUPERAÇÃO FINAL"]
TITULOS = ["1º Bim", "2º Bim", "Rec. 1º sem", "3º Bim", "4º Bim", "Rec. 2º sem", "Rec. final"]


def ordem(periodo):
    return (ORDEM.index(periodo) if periodo in ORDEM else len(ORDEM), periodo)


def quadros_notas(aluno, usuario):
    """Um quadro por ano e turma. Retorna None se o usuário não pode ver."""
    if not usuario.tem_perfil(*PERFIS_QUE_VEEM_NOTAS):
        return None
    if not aluno.ra:
        return []

    grupos = {}
    notas = (Nota.objects.filter(ra=aluno.ra)
             .select_related("disciplina", "responsavel")
             .order_by("-ano", "turma", "disciplina__nome"))
    for nota in notas:
        grupo = grupos.setdefault((nota.ano, nota.turma), {})
        grupo.setdefault(nota.disciplina.nome, {})[nota.periodo] = nota

    quadros = []
    for (ano, turma), disciplinas in grupos.items():
        periodos = sorted({p for valores in disciplinas.values() for p in valores}, key=ordem)
        linhas = [(nome, [valores.get(p) for p in periodos])
                  for nome, valores in disciplinas.items()]
        quadros.append({"ano": ano, "turma": turma, "periodos": periodos, "linhas": linhas,
                        "titulos": [TITULOS[ORDEM.index(p)] if p in ORDEM else p for p in periodos]})
    return quadros