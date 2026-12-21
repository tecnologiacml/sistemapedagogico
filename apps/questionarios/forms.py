from django import forms
from django.utils import timezone
from .models import Pergunta, Questionario

# Mesmas classes do restante da interface (o Tailwind é pré-compilado).
CAMPO = (
    "w-full px-3 py-2 bg-slate-50 border border-solid border-slate-200 rounded-xl "
    "text-sm text-slate-700 focus:outline-none focus:border-brand-800"
)


class EstiloMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if not isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs["class"] = CAMPO


class QuestionarioForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Questionario
        fields = ["titulo", "descricao"]
        widgets = {"descricao": forms.Textarea(attrs={"rows": 3})}


class PerguntaForm(EstiloMixin, forms.ModelForm):
    alternativas = forms.CharField(
        label="Alternativas",
        required=False,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text="Uma alternativa por linha (mínimo 2). Só vale para pergunta objetiva.",
    )

    class Meta:
        model = Pergunta
        fields = ["texto", "tipo", "obrigatoria"]
        widgets = {"texto": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["alternativas"].initial = "\n".join(o.texto for o in self.instance.opcoes.all())

    def clean(self):
        dados = super().clean()
        linhas = []
        if dados.get("tipo") == Pergunta.Tipo.OBJETIVA:
            for linha in (dados.get("alternativas") or "").splitlines():
                linha = " ".join(linha.split())
                if linha and linha not in linhas:
                    linhas.append(linha)
            if len(linhas) < 2:
                self.add_error("alternativas", "Informe ao menos 2 alternativas, uma por linha.")
            if any(len(l) > 200 for l in linhas):
                self.add_error("alternativas", "Cada alternativa pode ter no máximo 200 caracteres.")
        dados["lista_alternativas"] = linhas
        return dados


class DevolucaoForm(EstiloMixin, forms.Form):
    motivo = forms.CharField(label="Motivo da devolução", widget=forms.Textarea(attrs={"rows": 4}))


class AplicacaoForm(EstiloMixin, forms.Form):
    prazo = forms.DateField(
        label="Prazo para resposta",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def clean_prazo(self):
        prazo = self.cleaned_data["prazo"]
        if prazo < timezone.localdate():
            raise forms.ValidationError("O prazo não pode estar no passado.")
        return prazo