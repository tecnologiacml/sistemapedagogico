import csv
import io

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.alunos.models import Aluno
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import exige_permissao
from apps.usuarios.models import RegistroAuditoria

from . import services, services_ra
from .forms import UploadRAForm
from .models import Importacao, ImportacaoLinha

S = ImportacaoLinha.Situacao
ACAO = RegistroAuditoria.Acao

protegida = exige_permissao("pode_importar_planilhas")


def _atualizar_totais(imp):
    imp.total_validas = imp.linhas.filter(situacao=S.VALIDA).count()
    imp.total_erros = imp.linhas.filter(situacao=S.ERRO).count()
    imp.save(update_fields=["total_validas", "total_erros"])


def _com_rotulo(linhas):
    for l in linhas:
        l.rotulo_categoria = services_ra.CATEGORIAS.get((l.dados or {}).get("categoria", ""), "Problema")
    return linhas


@protegida
def importar_ra(request):
    form = UploadRAForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        arquivo = form.cleaned_data["arquivo"]
        try:
            imp = services_ra.criar_previa_ra(
                usuario=request.user, nome_arquivo=arquivo.name, conteudo=arquivo.read()
            )
        except services_ra.ArquivoInvalido as exc:
            form.add_error("arquivo", str(exc))
        else:
            return redirect("importacao:previa_ra", pk=imp.pk)
    return render(request, "importacao/importar_ra.html", {"form": form})


@protegida
def previa_ra(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    if imp.status != Importacao.Status.PREVIA:
        return redirect("importacao:resultado_ra", pk=imp.pk)

    if request.method == "POST":
        acao = request.POST.get("acao")

        if acao == "cancelar":
            services.cancelar(imp)  # limpa os dados pessoais da prévia e marca como cancelada
            registrar_evento(request.user, ACAO.IMPORTACAO_CANCELADA, objeto=f"Importação de RA #{imp.pk}")
            messages.info(request, "Importação de RA cancelada. Nenhum aluno foi alterado.")
            return redirect("importacao:importar_ra")

        if acao == "excluir":
            linha = get_object_or_404(imp.linhas, pk=request.POST.get("linha_id"), situacao__in=[S.VALIDA, S.ERRO])
            linha.situacao = S.EXCLUIDO
            linha.dados = {}
            linha.save(update_fields=["situacao", "dados"])
            _atualizar_totais(imp)
            messages.success(request, "Linha removida da prévia.")
            return redirect("importacao:previa_ra", pk=imp.pk)

        if acao == "vincular_aluno":
            linha = get_object_or_404(imp.linhas, pk=request.POST.get("linha_id"), situacao__in=[S.VALIDA, S.ERRO])
            aluno_id = (request.POST.get("aluno_id") or "").strip()
            aluno = (
                Aluno.objects.filter(pk=aluno_id).values("id", "nome", "ra", "serie", "bairro", "cidade").first()
                if aluno_id.isdigit() else None
            )
            if not aluno:
                messages.error(request, "Selecione um aluno válido do sistema.")
                return redirect("importacao:previa_ra", pk=imp.pk)
            dados = dict(linha.dados)
            if dados.get("categoria") == "invalido" or not dados.get("ra"):
                messages.error(request, "Esta linha não tem um RA válido; remova-a e corrija a planilha.")
                return redirect("importacao:previa_ra", pk=imp.pk)

            vistos_ra, vistos_aluno = services_ra.mapa_vistos(imp, excluir_pk=linha.pk)
            erros, categoria = services_ra.conflitos_ra(
                aluno, dados["ra"], services_ra.donos_de_ra(), vistos_ra, vistos_aluno
            )
            dados.update({
                "aluno_id": aluno["id"],
                "aluno_label": f"{aluno['nome']} (nº {aluno['id']})",
                "categoria": categoria,
                "preencher": [] if erros else services_ra.campos_a_preencher(aluno, dados),
            })
            linha.dados = dados
            if erros:
                linha.situacao = S.ERRO
                linha.motivo = "; ".join(erros)
                linha.aviso = ""
                messages.error(request, f"Linha {linha.numero_linha}: " + "; ".join(erros))
            else:
                linha.situacao = S.VALIDA
                linha.motivo = ""
                linha.aviso = "Aluno vinculado manualmente."
                messages.success(request, f"Linha {linha.numero_linha} vinculada a {aluno['nome']}.")
            linha.save(update_fields=["dados", "situacao", "motivo", "aviso"])
            _atualizar_totais(imp)
            return redirect("importacao:previa_ra", pk=imp.pk)

        if acao == "confirmar":
            validas = imp.linhas.filter(situacao=S.VALIDA).count()
            if not validas:
                messages.error(request, "Não existem linhas válidas para gravar.")
                return redirect("importacao:previa_ra", pk=imp.pk)
            services_ra.confirmar_ra(imp, request.user)
            registrar_evento(
                request.user, ACAO.IMPORTACAO_CONFIRMADA,
                objeto=f"Importação de RA #{imp.pk}",
                alteracoes=[{"campo": "RAs gravados", "antes": "", "depois": str(validas)}],
            )
            return redirect("importacao:resultado_ra", pk=imp.pk)

    validas = list(imp.linhas.filter(situacao=S.VALIDA))
    rejeitadas = _com_rotulo(list(imp.linhas.filter(situacao=S.ERRO)))
    resumo = {chave: 0 for chave in services_ra.CATEGORIAS}
    for l in rejeitadas:
        chave = (l.dados or {}).get("categoria") or "invalido"
        resumo[chave] = resumo.get(chave, 0) + 1

    contexto = {
        "imp": imp,
        "validas": validas,
        "rejeitadas": rejeitadas,
        "resumo": resumo,
        "com_aviso": imp.linhas.exclude(aviso="").exclude(situacao__in=[S.ERRO, S.EXCLUIDO]),
        "excluidas": imp.linhas.filter(situacao=S.EXCLUIDO).count(),
        "alunos_opcoes": Aluno.objects.order_by("nome").values("id", "nome", "ra"),
    }
    return render(request, "importacao/previa_ra.html", contexto)


@protegida
def resultado_ra(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    if imp.status == Importacao.Status.PREVIA:
        return redirect("importacao:previa_ra", pk=imp.pk)
    contexto = {
        "imp": imp,
        "rejeitadas": imp.linhas.filter(situacao__in=[S.ERRO, S.REJEITADO]),
        "com_aviso": imp.linhas.exclude(aviso="").exclude(situacao__in=[S.ERRO, S.REJEITADO]),
    }
    return render(request, "importacao/resultado_ra.html", contexto)


@protegida
def problemas_ra_csv(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    linhas = _com_rotulo(list(imp.linhas.filter(situacao__in=[S.ERRO, S.REJEITADO]).order_by("id")))

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Aba", "Linha", "ID (RA)", "Nome", "Série", "Tipo", "Motivo"])
    for l in linhas:
        d = l.dados or {}
        writer.writerow([d.get("aba", ""), l.numero_linha, l.ra, l.nome, d.get("serie", ""), l.rotulo_categoria, l.motivo])

    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="ra_problemas_importacao_{imp.pk}.csv"'
    return resp