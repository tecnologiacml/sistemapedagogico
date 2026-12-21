import re

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import AnoLetivo, Matricula, Serie, Turma, Unidade

# Unidades que sempre aparecem na lista (mesmo que ainda não existam no banco)
UNIDADES_PADRAO = ["CENTRO", "CHIARA"]


def _normalizar(texto):
    """Tira espaços sobrando: '  1º   ANO ' -> '1º ANO'."""
    return " ".join((texto or "").split())


def _campo_escolher_ou_digitar(rotulo, lista, exemplo, **extra):
    """Campo de texto ligado a uma <datalist>: o usuário escolhe uma opção existente OU digita uma nova."""
    attrs = {"list": lista, "autocomplete": "off", "placeholder": exemplo}
    attrs.update(extra.pop("attrs", {}))
    return forms.CharField(label=rotulo, widget=forms.TextInput(attrs=attrs), **extra)


class TurmaForm(forms.ModelForm):
    """Turma: nível de ensino (lista) > série (escolher ou digitar) > turma (número/letra) > turno (lista).

    Série, unidade e ano letivo podem ser escolhidos OU digitados. Se o digitado já existe (sem diferenciar
    maiúsculas/minúsculas), usa o que existe; se não, cria ao salvar (só se o formulário inteiro for válido).
    """

    nivel = forms.ChoiceField(label="Nível de ensino", choices=[])
    serie = _campo_escolher_ou_digitar("Série", "opcoes-serie", "Ex.: 6º ANO", max_length=100)
    unidade = _campo_escolher_ou_digitar("Unidade", "opcoes-unidade", "Selecione ou digite…", max_length=100)
    ano_letivo = _campo_escolher_ou_digitar(
        "Ano letivo", "opcoes-ano", "Ex.: 2026", max_length=4, attrs={"inputmode": "numeric"}
    )

    class Meta:
        model = Turma
        # serie/unidade/ano_letivo/nivel ficam de fora de propósito: são resolvidos no clean() e no save()
        fields = ["nome", "turno", "ativa"]

    field_order = ["nivel", "serie", "nome", "turno", "unidade", "ano_letivo", "ativa"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._serie = self._unidade = self._ano = None  # objetos já existentes, se houver

        # opções mostradas nas listas (o template desenha as <datalist>)
        series = list(Serie.objects.all())
        self.opcoes_serie = [s.nome for s in series]
        self.series_por_nivel = {n: [s.nome for s in series if s.nivel == n] for n, _ in Serie.Nivel.choices}
        self.series_por_nivel["sem_nivel"] = [s.nome for s in series if not s.nivel]
        self.series_por_nivel["todas"] = self.opcoes_serie

        existentes = list(Unidade.objects.filter(ativa=True).values_list("nome", flat=True))
        vistos = {n.upper() for n in existentes}
        self.opcoes_unidade = existentes + [n for n in UNIDADES_PADRAO if n.upper() not in vistos]

        self.opcoes_ano = list(AnoLetivo.objects.values_list("ano", flat=True))

        self.fields["nivel"].choices = [("", "Selecione o nível…")] + list(Serie.Nivel.choices)
        if self.instance.pk:
            self.initial.update(
                nivel=self.instance.serie.nivel,
                serie=self.instance.serie.nome,
                unidade=self.instance.unidade.nome,
                ano_letivo=str(self.instance.ano_letivo.ano),
            )
        else:
            self.initial.setdefault("ano_letivo", str(timezone.localdate().year))

        self.fields["nome"].label = "Turma"
        self.fields["nome"].widget.attrs["placeholder"] = "Ex.: 1º, 2º..."

        # Turno: lista com Manhã e Tarde, obrigatório
        self.fields["turno"].required = True
        self.fields["turno"].choices = [("", "Selecione o turno…")] + list(Turma.Turno.choices)

        for campo in self.fields.values():
            if isinstance(campo.widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(campo.widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            campo.widget.attrs.setdefault("class", css)

    # ---------- validação ----------
    def clean_nome(self):
        return _normalizar(self.cleaned_data["nome"])

    def clean_serie(self):
        nome = _normalizar(self.cleaned_data["serie"])
        if not nome:
            raise ValidationError("Informe a série.")
        nivel = self.cleaned_data.get("nivel")
        existente = Serie.objects.filter(nome__iexact=nome).first()
        if existente and nivel and existente.nivel and existente.nivel != nivel:
            raise ValidationError(
                f'A série "{existente.nome}" é do nível {existente.get_nivel_display()}. '
                "Escolha o nível correspondente."
            )
        self._serie = existente
        return existente.nome if existente else nome.upper()

    def clean_unidade(self):
        nome = _normalizar(self.cleaned_data["unidade"])
        if not nome:
            raise ValidationError("Informe a unidade.")
        existente = Unidade.objects.filter(nome__iexact=nome).first()
        if existente and not existente.ativa and existente.pk != self.instance.unidade_id:
            raise ValidationError(f'A unidade "{existente.nome}" está inativa. Reative-a antes de usá-la.')
        self._unidade = existente
        return existente.nome if existente else nome.upper()

    def clean_ano_letivo(self):
        texto = _normalizar(self.cleaned_data["ano_letivo"])
        if not re.fullmatch(r"\d{4}", texto) or not 2000 <= int(texto) <= 2100:
            raise ValidationError("Informe o ano com 4 números, por exemplo 2026.")
        ano = int(texto)
        self._ano = AnoLetivo.objects.filter(ano=ano).first()
        return ano

    def clean(self):
        dados = super().clean()
        nome, turno = dados.get("nome"), dados.get("turno")
        # Só pode haver conflito se série, unidade e ano letivo já existem (senão é a primeira turma deles)
        if (nome and turno and dados.get("serie") and dados.get("unidade") and dados.get("ano_letivo")
                and self._serie and self._unidade and self._ano):
            repetida = (
                Turma.objects.filter(
                    unidade=self._unidade, ano_letivo=self._ano, serie=self._serie,
                    turno=turno, nome__iexact=nome,
                )
                .exclude(pk=self.instance.pk)
                .exists()
            )
            if repetida:
                self.add_error("nome", "Já existe esta turma nesta unidade, ano letivo, série e turno.")
        return dados

    # ---------- gravação ----------
    @transaction.atomic
    def save(self, commit=True):
        turma = super().save(commit=False)
        nivel = self.cleaned_data["nivel"]

        if self._serie is None:
            ultima = Serie.objects.aggregate(m=Max("ordem"))["m"] or 0
            self._serie = Serie.objects.create(nome=self.cleaned_data["serie"], nivel=nivel, ordem=ultima + 1)
        elif not self._serie.nivel:  # série antiga sem nível: aproveita para preencher
            self._serie.nivel = nivel
            self._serie.save(update_fields=["nivel"])
        if self._unidade is None:
            self._unidade = Unidade.objects.create(nome=self.cleaned_data["unidade"])
        if self._ano is None:
            self._ano = AnoLetivo.objects.create(ano=self.cleaned_data["ano_letivo"])

        turma.serie, turma.unidade, turma.ano_letivo = self._serie, self._unidade, self._ano
        if commit:
            turma.save()
        return turma


class MatriculaForm(forms.Form):
    turma = forms.ModelChoiceField(
        label="Turma", queryset=Turma.objects.none(), empty_label="Selecione a turma…"
    )
    data_inicio = forms.DateField(
        label="Data da matrícula",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, aluno, **kwargs):
        super().__init__(*args, **kwargs)
        self.aluno = aluno
        self.atual = aluno.matriculas.select_related("turma").filter(
            situacao=Matricula.Situacao.ATIVA
        ).first()
        turmas = Turma.objects.filter(ativa=True).select_related("serie", "unidade", "ano_letivo")
        self.fields["turma"].queryset = turmas
        self.fields["turma"].label_from_instance = (
            lambda t: f"{t.ano_letivo} · {t.unidade} · {t.serie} · {t.nome}"
            + (f" · {t.get_turno_display()}" if t.turno else "")
        )
        self.fields["data_inicio"].initial = timezone.localdate()
        self.fields["turma"].widget.attrs.setdefault("class", "form-select")
        self.fields["data_inicio"].widget.attrs.setdefault("class", "form-control")

    def clean_turma(self):
        turma = self.cleaned_data["turma"]
        if self.atual and self.atual.turma_id == turma.pk:
            raise forms.ValidationError("O aluno já está matriculado nesta turma.")
        return turma

    def clean_data_inicio(self):
        data = self.cleaned_data["data_inicio"]
        if self.atual and data < self.atual.data_inicio:
            raise forms.ValidationError(
                f"A data não pode ser anterior ao início da matrícula atual ({self.atual.data_inicio:%d/%m/%Y})."
            )
        return data


class ImportarMatriculasForm(forms.Form):
    arquivo = forms.FileField(
        label="Planilha (CSV)",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv", "class": "form-control"}),
    )
    data_inicio = forms.DateField(
        label="Data das matrículas",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data_inicio"].initial = timezone.localdate()

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if not arquivo.name.lower().endswith(".csv"):
            raise forms.ValidationError("Envie um arquivo .csv (no Excel: Salvar como > CSV).")
        if arquivo.size > 2 * 1024 * 1024:
            raise forms.ValidationError("O arquivo passa de 2 MB.")
        return arquivo