import csv
import secrets
from functools import wraps
from django.apps import apps
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from .validacao import erros_matricula

from .forms import ImportarForm, NotaForm
from .models import Disciplina, ModeloTurma, Nota
from .planilha import ler_csv



def opcoes_ra():
    nomes = {}
    try:
        Aluno = apps.get_model("alunos", "Aluno")
        campos = {f.name for f in Aluno._meta.get_fields()}
    except LookupError:
        campos = set()
    if "ra" in campos:
        campo_nome = next((c for c in ("nome_completo", "nome") if c in campos), None)
        for aluno in Aluno.objects.all():
            if aluno.ra:
                nomes[str(aluno.ra)] = str(getattr(aluno, campo_nome)) if campo_nome else ""
    for ra in Nota.objects.values_list("ra", flat=True):
        nomes.setdefault(ra, "")
    return sorted(nomes.items())

def protegida(view):
    @wraps(view)
    def interna(request, *args, **kwargs):
        usuario = request.user
        if not (usuario.is_superuser or usuario.perfil == "secretaria"):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return login_required(interna)


def achar_disciplina(nome):
    # comparação em Python: no SQLite, iexact não ignora caixa em letras acentuadas
    return next((d for d in Disciplina.objects.all()
                 if d.nome.casefold() == nome.casefold()), None)


def salvar(usuario, fonte, ra, ano, turma, disciplina, periodo, valor):
    Nota.objects.update_or_create(
        ra=ra, ano=ano, turma=turma.strip().upper(), disciplina=disciplina,
        periodo=periodo.strip().upper(),
        defaults={"valor": valor, "fonte": fonte[:120], "responsavel": usuario})


CAMPO_NOTA = forms.DecimalField(
    required=False, min_value=0, max_value=10, max_digits=4, decimal_places=2)


@protegida
def lancar(request):
    form = NotaForm(request.POST or None)
    disciplinas = list(Disciplina.objects.all())
    linhas = [{"d": d, "valor": request.POST.get(f"d_{d.pk}", "")} for d in disciplinas]
    nomes = request.POST.getlist("nova_nome")[:60]
    valores = request.POST.getlist("nova_nota")[:60]
    novas = [(n.strip(), v.strip()) for n, v in zip(nomes, valores)]
    erros = []

    if request.method == "POST":
        digitadas = [(x["d"].nome, x["valor"].strip()) for x in linhas] + novas
        notas, vistas = [], set()
        for nome, texto in digitadas:
            if not texto:
                continue  # em branco: não altera nada
            if not nome or len(nome) > 80:
                erros.append("Informe um nome de disciplina com até 80 letras.")
            elif nome.casefold() in vistas:
                erros.append(f"{nome}: disciplina repetida.")
            else:
                vistas.add(nome.casefold())
                try:  # o traço registra "não disponível"
                    valor = None if texto == "-" else CAMPO_NOTA.clean(texto.replace(",", "."))
                    notas.append((nome, valor))
                except ValidationError:
                    erros.append(f"{nome}: nota inválida ({texto}). Use de 0 a 10.")
        if not notas and not erros:
            erros.append("Preencha pelo menos uma nota.")

        if form.is_valid() and not erros:
            d = form.cleaned_data
            erros += erros_matricula([d["ra"]], d["ano"], d["turma"])     
        if form.is_valid() and not erros:
            criadas = [n for n, _ in notas if not achar_disciplina(n)]
            with transaction.atomic():
                for nome, valor in notas:
                    disciplina = achar_disciplina(nome) or Disciplina.objects.create(nome=nome)
                    salvar(request.user, "manual", disciplina=disciplina,
                           valor=valor, **form.cleaned_data)
            messages.success(request, f"{len(notas)} nota(s) salva(s).")
            if criadas:
                messages.warning(request, f"Disciplina(s) nova(s) criada(s): {', '.join(criadas)}.")
            return redirect("notas:lancar")

    def opcoes(campo):
        usados = set(Nota.objects.values_list(campo, flat=True))
        if campo != "ra":
            usados |= set(ModeloTurma.objects.values_list(campo, flat=True))
        return sorted(usados)

    novas = [(n, v) for n, v in novas if n or v] or [("", "")]
    return render(request, "notas/lancar.html", {
        "form": form, "disciplinas": [d.nome for d in disciplinas], "novas": novas, "erros": erros,
        "lista_ra":opcoes_ra(), "lista_ano": opcoes("ano"), "lista_turma": opcoes("turma")})


@protegida
def disciplinas(request):
    if request.method == "POST":
        nome = " ".join(request.POST.get("nome", "").split())
        if not nome or len(nome) > 80:
            messages.error(request, "Informe um nome com até 80 letras.")
        elif achar_disciplina(nome):
            messages.warning(request, f"{nome} já está cadastrada.")
        else:
            Disciplina.objects.create(nome=nome)
            messages.success(request, f"{nome} cadastrada.")
        return redirect("notas:disciplinas")
    return render(request, "notas/disciplinas.html", {"disciplinas": Disciplina.objects.all()})


@protegida
def modelo_csv(request):
    ano, turma = request.GET.get("ano", ""), request.GET.get("turma", "").strip()
    modelo = (ModeloTurma.objects.filter(ano=ano, turma__iexact=turma).first()
              if ano.isdecimal() else None)
    disciplinas = modelo.disciplinas.all() if modelo else Disciplina.objects.all()
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = 'attachment; filename="modelo_notas.csv"'
    resposta.write("\ufeff")
    csv.writer(resposta, delimiter=";").writerow(["RA"] + [d.nome for d in disciplinas])
    return resposta


@protegida
def importar(request):
    form, contexto = ImportarForm(), {}
    if request.method == "POST" and "confirmar" in request.POST:
        dados = request.session.pop("importacao", None)
        if not dados or dados["token"] != request.POST.get("token"):
            messages.error(request, "Prévia expirada. Envie o arquivo novamente.")
            return redirect("notas:importar")
        _, notas, erros = ler_csv(dados["texto"])
        erros = erros or erros_matricula([n[0] for n in notas], dados["ano"], dados["turma"])
        if erros:
            messages.error(request, " ".join(erros[:5]))
        else:
            with transaction.atomic():
                for ra, nome, valor in notas:
                    disciplina = achar_disciplina(nome) or Disciplina.objects.create(nome=nome)
                    salvar(request.user, dados["fonte"], ra, dados["ano"], dados["turma"],
                           disciplina, dados["periodo"], valor)
            messages.success(request, f"{len(notas)} notas importadas.")
        return redirect("notas:importar")

    if request.method == "POST":
        request.session.pop("importacao", None)
        form = ImportarForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            arquivo = d["arquivo"]
            if arquivo.size > 1_000_000:
                contexto["erros"] = ["Arquivo maior que 1 MB."]
            else:
                bruto = arquivo.read()
                try:
                    texto = bruto.decode("utf-8-sig")
                except UnicodeDecodeError:
                    texto = bruto.decode("cp1252", errors="replace")  # CSV do Excel
                disciplinas, notas, erros = ler_csv(texto)
                erros = erros or erros_matricula([n[0] for n in notas], d["ano"], d["turma"])
                contexto = {"erros": erros, "notas": notas}
                if not erros:
                    token = secrets.token_urlsafe(16)
                    request.session["importacao"] = {
                        "token": token, "texto": texto, "ano": d["ano"], "turma": d["turma"],
                        "periodo": d["periodo"], "fonte": f"planilha: {arquivo.name}"}
                    contexto.update(token=token, destino=d, novas=[
                        n for n in disciplinas if not achar_disciplina(n)])
    return render(request, "notas/importar.html", {"form": form, **contexto})