from django import forms
from django.apps import apps
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .models import Nota
from .views import protegida

CAMPO = forms.DecimalField(min_value=0, max_value=10, max_digits=4, decimal_places=2)


def voltar_para(nota):
    try:
        aluno = apps.get_model("alunos", "Aluno").objects.filter(ra=nota.ra).first()
    except LookupError:
        aluno = None
    return reverse("alunos:detalhe", args=[aluno.pk]) if aluno else reverse("notas:lancar")


@protegida
def editar_nota(request, pk):
    nota = get_object_or_404(Nota.objects.select_related("disciplina"), pk=pk)
    erro = ""
    if request.method == "POST":
        texto = request.POST.get("valor", "").strip()
        try:
            valor = None if texto == "-" else CAMPO.clean(texto.replace(",", "."))
        except ValidationError:
            erro = "Informe uma nota de 0 a 10, ou um traço (-) para não disponível."
        else:
            if valor != nota.valor:
                with transaction.atomic():
                    nota.valor, nota.fonte, nota.responsavel = valor, "edição manual", request.user
                    nota.save()
                messages.success(request, "Nota atualizada.")
            return redirect(voltar_para(nota))
    return render(request, "notas/editar_nota.html", {
        "nota": nota, "erro": erro, "voltar": voltar_para(nota),
        "historico": nota.historico.select_related("alterado_por")})
