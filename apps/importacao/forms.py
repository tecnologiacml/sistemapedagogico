from django import forms

from apps.alunos.models import Aluno

from .services import TAMANHO_MAXIMO

EXTENSOES_ALUNOS = (".csv", ".xlsx")
EXTENSOES_ENCONTROS = (".csv", ".xlsx")
EXTENSOES_RA = (".csv", ".xlsx")


def _validar_arquivo(arq, extensoes, mensagem):
    if not arq.name.lower().endswith(extensoes):
        raise forms.ValidationError(mensagem)
    if arq.size > TAMANHO_MAXIMO:
        raise forms.ValidationError("O arquivo passa de 5 MB.")
    return arq


class UploadCSVForm(forms.Form):
    arquivo = forms.FileField(
        label="Arquivo (.csv ou .xlsx)",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,.xlsx"}),
        help_text="Aceita CSV ou planilha Excel (.xlsx, usando a primeira aba).",
    )
    unidade = forms.ChoiceField(
        required=False,
        label="Unidade padrão (opcional)",
        choices=[("", "— Sem unidade padrão —")] + list(Aluno.Unidade.choices),
        help_text="Usada só para os alunos que vierem sem unidade no arquivo. "
        "Se deixar em branco, eles são cadastrados sem unidade.",
    )
    atualizar_existentes = forms.BooleanField(
        required=False,
        label="Atualizar alunos que já estão cadastrados",
        help_text="Desmarcado: alunos já cadastrados são rejeitados como duplicados. "
        "Marcado: os campos preenchidos no arquivo alteram o cadastro existente.",
    )

    def clean_arquivo(self):
        return _validar_arquivo(
            self.cleaned_data["arquivo"], EXTENSOES_ALUNOS,
            "Envie um arquivo .csv ou .xlsx (no Excel: Salvar como > Pasta de Trabalho ou CSV).",
        )


class UploadEncontrosForm(forms.Form):
    arquivo = forms.FileField(
        label="Planilha ou CSV de encontros (.xlsx ou .csv)",
        help_text="Aceita arquivo Excel (.xlsx, usando a aba 'Registro Geral' quando existir) ou CSV.",
    )

    def clean_arquivo(self):
        return _validar_arquivo(self.cleaned_data["arquivo"], EXTENSOES_ENCONTROS, "Envie um arquivo .xlsx ou .csv.")


class UploadRAForm(forms.Form):
    arquivo = forms.FileField(
        label="Planilha do Registro de Alunos (RA) (.xlsx ou .csv)",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,.xlsx"}),
        help_text="Precisa ter as colunas ID (o RA) e Nome Completo. Série, Bairro e Município são opcionais. "
        "No .xlsx, todas as abas são lidas (ex.: Centro e Chiara).",
    )

    def clean_arquivo(self):
        return _validar_arquivo(self.cleaned_data["arquivo"], EXTENSOES_RA, "Envie um arquivo .xlsx ou .csv.")