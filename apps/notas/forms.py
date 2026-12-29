from django import forms
from django.apps import apps
from django.core.exceptions import FieldDoesNotExist


def turmas_cadastradas():
    try:
        Turma = apps.get_model("turmas", "Turma")
        Turma._meta.get_field("nome")
    except (LookupError, FieldDoesNotExist):
        return []  # sem cadastro reconhecido: o campo fica para digitar
    return sorted({str(n) for n in Turma.objects.values_list("nome", flat=True) if n})


def campo_periodo():
    return forms.CharField(
        label="Período", max_length=30,
        widget=forms.TextInput(attrs={"list": "lista-periodo", "class": "form-control"}))


class ComTurma(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        nomes = turmas_cadastradas()
        if nomes:
            self.fields["turma"] = forms.ChoiceField(
                choices=[("", "Selecione")] + [(n, n) for n in nomes],
                widget=forms.Select(attrs={"class": "form-select"}))


class NotaForm(ComTurma):
    ra = forms.CharField(label="R.A.", max_length=20,
                         widget=forms.TextInput(attrs={"list": "lista-ra", "class": "form-control"}))
    ano = forms.IntegerField(min_value=2000, max_value=2100,
                             widget=forms.NumberInput(attrs={"list": "lista-ano", "class": "form-control"}))
    turma = forms.CharField(max_length=40,
                            widget=forms.TextInput(attrs={"list": "lista-turma", "class": "form-control"}))
    periodo = campo_periodo()


class ImportarForm(ComTurma):
    ano = forms.IntegerField(min_value=2000, max_value=2100,
                             widget=forms.NumberInput(attrs={"class": "form-control"}))
    turma = forms.CharField(max_length=40,
                            widget=forms.TextInput(attrs={"class": "form-control"}))
    periodo = campo_periodo()
    arquivo = forms.FileField(label="Arquivo CSV",
                              widget=forms.FileInput(attrs={"class": "form-control"}))