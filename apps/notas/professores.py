from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Disciplina, Professor
from .views import achar_disciplina, protegida


def limpo(request, campo):
    return " ".join(request.POST.get(campo, "").split())


@protegida
def editar(request, pk):
    disciplina = get_object_or_404(Disciplina, pk=pk)
    if request.method == "POST":
        acao, nome = request.POST.get("acao"), limpo(request, "nome")
        if acao == "disciplina":
            outra = achar_disciplina(nome)
            if not nome or len(nome) > 80 or (outra and outra.pk != disciplina.pk):
                messages.error(request, "Nome vazio, longo ou já usado.")
            else:
                disciplina.nome = nome
                disciplina.save()
                messages.success(request, "Disciplina atualizada.")
        elif acao == "novo":
            ano, turma = limpo(request, "ano"), limpo(request, "turma").upper()
            if (not nome or len(nome) > 120 or len(turma) > 40
                    or not (ano.isdecimal() and 2000 <= int(ano) <= 2100)):
                messages.error(request, "Informe o professor e o ano.")
            else:
                with transaction.atomic():
                    # quem estava na mesma turma e ano vai para o histórico
                    disciplina.professores.filter(ano=ano, turma=turma, fim=None).update(
                        fim=timezone.localdate())
                    Professor.objects.create(
                        disciplina=disciplina, nome=nome, ano=ano, turma=turma)
                messages.success(request, "Professor registrado.")
        else:
            professor = get_object_or_404(disciplina.professores, pk=request.POST.get("professor"))
            if acao == "encerrar" and not professor.fim:
                professor.fim = timezone.localdate()
            elif acao == "corrigir" and nome and len(nome) <= 120:
                professor.nome = nome
            professor.save()
        return redirect("notas:editar_disciplina", pk=pk)
    return render(request, "notas/disciplina.html", {
        "disciplina": disciplina, "professores": disciplina.professores.all(),
        "ano_atual": timezone.localdate().year})