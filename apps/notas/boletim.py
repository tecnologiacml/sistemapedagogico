import csv
import io
import re
import secrets
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

from django import forms
from django.apps import apps
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from openpyxl import load_workbook
from .validacao import erros_matricula

from .forms import ComTurma
from .views import achar_disciplina, protegida, salvar


class Tabelas(HTMLParser):
    """Transforma as tabelas HTML em grades, respeitando colspan e rowspan."""

    def __init__(self):
        super().__init__()
        self.tabelas, self.pilha = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.pilha.append({"linhas": [], "celula": None})
            self.tabelas.append(self.pilha[-1]["linhas"])
        elif self.pilha and tag == "tr":
            self.pilha[-1]["linhas"].append([])
        elif self.pilha and tag in ("td", "th") and self.pilha[-1]["linhas"]:
            def numero(nome):
                valor = attrs.get(nome) or "1"
                return min(int(valor), 50) if valor.isdecimal() else 1
            self.pilha[-1]["celula"] = [[], numero("colspan"), numero("rowspan")]
            self.pilha[-1]["linhas"][-1].append(self.pilha[-1]["celula"])

    def handle_endtag(self, tag):
        if tag == "table" and self.pilha:
            self.pilha.pop()
        elif tag in ("td", "th") and self.pilha:
            self.pilha[-1]["celula"] = None

    def handle_data(self, texto):
        if self.pilha and self.pilha[-1]["celula"]:
            self.pilha[-1]["celula"][0].append(texto)

    def grades(self):
        for linhas in self.tabelas:
            ocupado, grade = {}, []
            for i, linha in enumerate(linhas):
                coluna = 0
                for partes, largura, altura in linha:
                    while (i, coluna) in ocupado:
                        coluna += 1
                    texto = " ".join("".join(partes).split())
                    for a in range(altura):
                        for b in range(largura):
                            ocupado[(i + a, coluna + b)] = texto
                    coluna += largura
                largura_total = max((c for r, c in ocupado if r == i), default=-1) + 1
                grade.append([ocupado.get((i, c), "") for c in range(largura_total)])
            yield grade


def grades_do_arquivo(bruto):
    if bruto[:2] == b"PK":  # xlsx
        planilha = load_workbook(io.BytesIO(bruto), data_only=True)
        return [[["" if v is None else v for v in linha]
                 for linha in aba.iter_rows(values_only=True)] for aba in planilha.worksheets]
    if bruto[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("Excel antigo não é aceito. Abra e salve como .xlsx.")
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252", errors="replace")
    if "<table" in texto.lower():  # .xls do sistema da escola
        leitor = Tabelas()
        leitor.feed(texto)
        return list(leitor.grades())
    separador = max(";\t,", key=texto.count)
    return [list(csv.reader(io.StringIO(texto), delimiter=separador))]


def texto_de(valor):
    return " ".join(str(valor).split())


def ler_boletim(bruto):
    """Retorna (nome do aluno, notas, erros). Nota vazia nunca vira zero."""
    nomes, achados = set(), []
    for grade in grades_do_arquivo(bruto):
        for i, linha in enumerate(grade):
            for j, celula in enumerate(linha):
                t = texto_de(celula)
                if t.lower().startswith("aluno:"):
                    nome = t[6:].strip()
                    if not nome:  # nome na célula seguinte
                        nome = next((texto_de(c) for c in linha[j + 1:] if texto_de(c)), "")
                    nomes.add(nome.casefold() and nome)
            primeira = texto_de(linha[0]).casefold() if linha else ""
            if primeira in ("componente curricular", "disciplina"):
                anterior = texto_de(grade[i - 1][0]).casefold() if i else ""
                if anterior != primeira:
                    achados.append((grade, i))
    if len(achados) != 1 or len({n.casefold() for n in nomes if n}) > 1:
        return "", [], ["Envie o boletim de um aluno por arquivo, no formato da escola."]

    grade, inicio = achados[0]
    colunas, recs = {}, []
    for linha in grade[inicio:inicio + 3]:
        for j, celula in enumerate(linha):
            t = texto_de(celula)
            bimestre = re.fullmatch(r"([1-4])\s*[º°o]?", t)
            if bimestre:  # só a primeira ocorrência: a segunda é de faltas
                periodo = f"{bimestre[1]}º BIMESTRE"
                if periodo not in colunas.values():
                    colunas[j] = periodo
            elif t.casefold() == "rec" and j not in recs:
                recs.append(j)
            elif t.upper() == "RF" and "RECUPERAÇÃO FINAL" not in colunas.values():
                colunas[j] = "RECUPERAÇÃO FINAL"
    dados = inicio + 1
    for k in range(inicio + 1, min(inicio + 3, len(grade))):
        sub = [texto_de(c).casefold() for c in grade[k]]
        # Infantil sem mesclagem: a linha começa em "1º", sem a coluna do nome
        if sub and re.fullmatch(r"1\s*[º°o]?", sub[0]):
            colunas = {n: f"{n}º BIMESTRE" for n in range(1, 5)}
            dados = k + 1
        # .xls da escola: cabeçalho sem células mescladas e sem a coluna do nome
        if sub and sub[0] == "nota" and "rec" in sub:
            bimestres = [j + 1 for j, t in enumerate(sub) if t == "nota"]
            if len(bimestres) != 4:
                return "", [], ["O cabeçalho do boletim é diferente do esperado."]
            colunas = {j: f"{n}º BIMESTRE" for n, j in enumerate(bimestres, start=1)}
            recs = [j + 1 for j, t in enumerate(sub) if t == "rec"]
            colunas[len(sub) + 1] = "RECUPERAÇÃO FINAL"
            dados = k + 1
    if not any("BIMESTRE" in p for p in colunas.values()):
        return "", [], ["Não encontrei as colunas 1º a 4º no boletim."]
    for semestre, j in enumerate(sorted(recs)[:2], start=1):
        colunas[j] = f"{semestre}º SEMESTRE REC"

    notas, erros, vistas = [], [], set()
    for linha in grade[dados:]:
        disciplina = texto_de(linha[0]) if linha else ""
        chave = disciplina.casefold()
        if chave.startswith(("total", "data de impress", "porcentagem")):
            break
        if not disciplina or chave in ("componente curricular", "disciplina"):
            continue
        if len(disciplina) > 80 or chave in vistas:
            erros.append(f"Disciplina repetida ou longa demais: {disciplina[:80]}")
            continue
        vistas.add(chave)
        for j, periodo in sorted(colunas.items()):
            celula = texto_de(linha[j]) if j < len(linha) else ""
            if celula in ("", "-"):
                continue
            try:
                valor = Decimal(celula.replace(",", "."))
                valido = valor.is_finite() and 0 <= valor <= 10
                valor = valor.quantize(Decimal("0.01")) if valido else valor
            except InvalidOperation:
                valido = False
            if valido:
                notas.append([disciplina, periodo, str(valor)])
            else:
                erros.append(f"{disciplina}, {periodo}: nota inválida ({celula}).")
    if not notas and not erros:
        erros.append("O boletim não tem notas preenchidas (comum no Infantil). Nada a importar.")
    return next((n for n in nomes if n), ""), notas, erros


class BoletimForm(ComTurma):
    ano = forms.IntegerField(min_value=2000, max_value=2100,
                             widget=forms.NumberInput(attrs={"class": "form-control"}))
    turma = forms.CharField(max_length=40,
                            widget=forms.TextInput(attrs={"class": "form-control"}))
    ra = forms.CharField(label="R.A. do aluno", max_length=20, widget=forms.TextInput(
        attrs={"class": "form-control", "list": "lista-ra"}))
    arquivo = forms.FileField(label="Boletim (.xls da escola, .xlsx ou .csv)", widget=forms.FileInput(
        attrs={"class": "form-control", "accept": ".xls,.xlsx,.csv"}))


def alunos():
    try:
        Aluno = apps.get_model("alunos", "Aluno")
        campos = {f.name for f in Aluno._meta.get_fields()}
    except LookupError:
        return {}
    nome = next((c for c in ("nome_completo", "nome") if c in campos), None)
    if "ra" not in campos or not nome:
        return {}
    return {str(ra): str(n) for ra, n in Aluno.objects.values_list("ra", nome) if ra}


@protegida
def importar_boletim(request):
    form, contexto = BoletimForm(), {}
    if request.method == "POST" and "confirmar" in request.POST:
        dados = request.session.pop("boletim", None)
        if not dados or dados["token"] != request.POST.get("token"):
            messages.error(request, "Prévia expirada. Envie o arquivo novamente.")
        elif erros := erros_matricula([dados["ra"]], dados["ano"], dados["turma"]):
            messages.error(request, erros[0])
        else:
            with transaction.atomic():
                for nome, periodo, valor in dados["notas"]:
                    disciplina = achar_disciplina(nome)
                    if not disciplina:
                        from .models import Disciplina
                        disciplina = Disciplina.objects.create(nome=nome)
                    salvar(request.user, dados["fonte"], dados["ra"], dados["ano"],
                           dados["turma"], disciplina, periodo, Decimal(valor))
            messages.success(request, f"{len(dados['notas'])} notas importadas.")
        return redirect("notas:boletim")

    cadastro = alunos()
    if request.method == "POST":
        request.session.pop("boletim", None)
        form = BoletimForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            arquivo, nome, notas = d["arquivo"], "", []
            if arquivo.size > 2_000_000:
                erros = ["Arquivo maior que 2 MB."]
            else:
                try:
                    nome, notas, erros = ler_boletim(arquivo.read())
                except ValueError as erro:
                    erros = [str(erro)]
                except Exception:  # arquivo corrompido
                    erros = ["Não consegui ler o arquivo."]
            registrado = cadastro.get(d["ra"])
            if (nome and registrado
                    and " ".join(registrado.split()).casefold() != nome.casefold()):
                erros.append(f"O boletim é de {nome}, mas o R.A. é de {registrado}.")
            erros += erros_matricula([d["ra"]], d["ano"], d["turma"])
            contexto["erros"] = erros
            if not erros:
                token = secrets.token_urlsafe(16)
                request.session["boletim"] = {
                    "token": token, "notas": notas, "ra": d["ra"], "ano": d["ano"],
                    "turma": d["turma"], "fonte": f"boletim: {arquivo.name}"}
                periodos = sorted({p for _, p, _ in notas})
                tabela = {}
                for disciplina, periodo, valor in notas:
                    tabela.setdefault(disciplina, {})[periodo] = valor.replace(".", ",")
                contexto.update(
                    token=token, total=len(notas), periodos=periodos, destino=d,
                    nome=nome, sem_cadastro=not (nome and registrado),
                    linhas=[(n, [v.get(p, "—") for p in periodos]) for n, v in tabela.items()],
                    novas=[n for n in tabela if not achar_disciplina(n)])
    return render(request, "notas/boletim.html",
                  {"form": form, "cadastro": sorted(cadastro.items()), **contexto})
