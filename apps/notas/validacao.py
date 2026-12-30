from apps.alunos.models import Aluno
from apps.turmas.models import Matricula


def erros_matricula(ras, ano, turma):
    """Um erro para cada R.A. inexistente ou sem matrícula na turma e ano."""
    turmas = {}
    matriculas = (Matricula.objects
                  .filter(aluno__ra__in=ras, turma__ano_letivo__ano=ano)
                  .exclude(situacao=Matricula.Situacao.CANCELADA)
                  .values_list("aluno__ra", "turma__nome"))
    for ra, nome in matriculas:
        turmas.setdefault(str(ra), set()).add(nome.strip().casefold())

    cadastrados = {str(ra) for ra in
                   Aluno.objects.filter(ra__in=ras).values_list("ra", flat=True)}

    erros = []
    for ra in dict.fromkeys(ras):  # sem repetir
        if ra not in cadastrados:
            erros.append(f"R.A. {ra}: aluno não cadastrado.")
        elif turma.strip().casefold() not in turmas.get(ra, set()):
            erros.append(f"R.A. {ra}: sem matrícula em {turma} no ano {ano}.")
    return erros