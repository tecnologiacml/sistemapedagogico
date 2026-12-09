from django import forms
from django.contrib.auth import get_user_model

from .models import Intervencao

User = get_user_model()


def tutores():
    """Usuários ativos com o perfil orientador (principal ou adicional)."""
    ids = [
        u.pk for u in User.objects.filter(is_active=True) if u.tem_perfil("orientador")
    ]
    return User.objects.filter(pk__in=ids).order_by("first_name", "username")


class IntervencaoForm(forms.ModelForm):
    """Só os campos que o analista preenche.

    Situação, analista, estudante e unidade ficam de fora de propósito:
    são definidos no servidor, para que toda intervenção nasça como proposta.
    """

    class Meta:
        model = Intervencao
        fields = ["tutor", "data_prevista", "descricao"]
        widgets = {
            "data_prevista": forms.DateInput(attrs={"type": "date"}),
            "descricao": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tutor"].queryset = tutores()
        self.fields["tutor"].label_from_instance = (
            lambda u: u.get_full_name() or u.username
        )
        self.fields["tutor"].widget.attrs["class"] = "form-select"
        self.fields["data_prevista"].widget.attrs["class"] = "form-control"
        self.fields["descricao"].widget.attrs["class"] = "form-control"


class DevolucaoForm(forms.Form):
    motivo = forms.CharField(
        label="Justificativa da devolução",
        widget=forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
        min_length=5,
        error_messages={"required": "Informe o motivo da devolução."},
    )

class AplicacaoForm(forms.Form):
    SITUACOES = [
        (Intervencao.Situacao.APLICADA, "Aplicada"),
        (Intervencao.Situacao.ADIADA, "Adiada"),
        (Intervencao.Situacao.NAO_REALIZADA, "Não realizada"),
    ]
    situacao = forms.ChoiceField(label="Situação da aplicação", choices=SITUACOES)