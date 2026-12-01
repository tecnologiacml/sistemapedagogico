from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import get_object_or_404, redirect, render

from apps.encontros.models import TEMAS, Encontro

from . import services_encontros
from .forms import UploadEncontrosForm
from .models import Importacao, ImportacaoLinha
import csv
import io
from django.http import HttpResponse
from apps.alunos.models import Aluno

PERMISSAO = "importacao.importar_alunos"
S = ImportacaoLinha.Situacao


def protegida(view):
    return login_required(permission_required(PERMISSAO, raise_exception=True)(view))


def _atualizar_totais(imp):
    imp.total_validas = imp.linhas.filter(situacao=S.VALIDA).count()
    imp.total_erros = imp.linhas.filter(situacao=S.ERRO).count()
    imp.save(update_fields=["total_validas", "total_erros"])


def _numeros_ocupados_para_linha(imp, linha_excluida_id=None):
    ocupados = {}
    for row in Encontro.objects.values("aluno_id", "numero"):
        ocupados.setdefault(row["aluno_id"], set()).add(row["numero"])

    for outra in imp.linhas.filter(situacao=S.VALIDA):
        if linha_excluida_id and outra.pk == linha_excluida_id:
            continue
        aid = outra.dados.get("aluno_id")
        num = outra.dados.get("numero")
        if aid and num:
            ocupados.setdefault(aid, set()).add(int(num))
    return ocupados


@protegida
def problemas_encontros_csv(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    linhas = imp.linhas.filter(situacao=S.ERRO).order_by("numero_linha")

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([
        "Linha",
        "RA",
        "Nome informado",
        "Nº informado",
        "Nº sugerido",
        "Data",
        "Motivo do problema",
    ])
    for l in linhas:
        d = l.dados or {}
        writer.writerow([
            l.numero_linha,
            d.get("ra", ""),
            d.get("nome", l.nome),
            d.get("numero", ""),
            d.get("numero_sugerido", ""),
            d.get("data", ""),
            l.motivo,
        ])

    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="encontros_problemas_importacao_{imp.pk}.csv"'
    return resp


@protegida
def importar_encontros(request):
    form = UploadEncontrosForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        arquivo = form.cleaned_data["arquivo"]
        try:
            imp = services_encontros.criar_previa_encontros(
                usuario=request.user,
                nome_arquivo=arquivo.name,
                conteudo=arquivo.read(),
            )
        except services_encontros.ArquivoInvalido as exc:
            form.add_error("arquivo", str(exc))
        else:
            return redirect("importacao:previa_encontros", pk=imp.pk)
    return render(request, "importacao/importar_encontros.html", {"form": form})


@protegida
def previa_encontros(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    if imp.status != Importacao.Status.PREVIA:
        return redirect("importacao:resultado_encontros", pk=imp.pk)

    if request.method == "POST":
        acao = request.POST.get("acao")

        if acao == "vincular_aluno":
            linha = get_object_or_404(imp.linhas, pk=request.POST.get("linha_id"), situacao__in=[S.VALIDA, S.ERRO])
            aluno_id_str = (request.POST.get("aluno_id") or "").strip()
            aluno = Aluno.objects.filter(pk=aluno_id_str).first()
            if not aluno:
                messages.error(request, "Selecione um aluno válido do sistema.")
                return redirect("importacao:previa_encontros", pk=imp.pk)

            dados = linha.dados.copy()
            dados["aluno_id"] = aluno.pk
            dados["aluno_label"] = f"{aluno.nome} (RA {aluno.ra or '—'})"
            dados["ra"] = aluno.ra or dados.get("ra", "")
            dados["nome"] = aluno.nome

            ocupados = _numeros_ocupados_para_linha(imp, linha_excluida_id=linha.pk)
            sugerido = services_encontros.proximo_numero_sugerido(aluno.pk, ocupados)
            dados["numero_sugerido"] = sugerido

            numero_atual = dados.get("numero")
            if not numero_atual:
                dados["numero"] = sugerido
                linha.situacao = S.VALIDA
                linha.motivo = ""
                linha.aviso = f"Aluno vinculado manualmente; usado nº {sugerido}."
            elif int(numero_atual) in ocupados.get(aluno.pk, set()):
                linha.situacao = S.ERRO
                linha.motivo = (
                    f"Aluno vinculado, mas já existe encontro nº {numero_atual}. "
                    f"Use o nº {sugerido} (sugerido) ou outro número livre."
                )
            else:
                linha.situacao = S.VALIDA
                linha.motivo = ""
                linha.aviso = "Aluno vinculado manualmente."

            linha.nome = dados["aluno_label"][:255]
            linha.ra = (dados.get("ra") or "")[:50]
            linha.dados = dados
            linha.save(update_fields=["nome", "ra", "dados", "situacao", "motivo", "aviso"])
            _atualizar_totais(imp)
            messages.success(request, f"Linha {linha.numero_linha} vinculada a {aluno.nome}.")
            return redirect("importacao:previa_encontros", pk=imp.pk)

        if acao == "cancelar":
            imp.status = Importacao.Status.CANCELADA
            imp.save(update_fields=["status"])
            messages.info(request, "Importação de encontros cancelada.")
            return redirect("importacao:importar_encontros")

        if acao == "excluir":
            linha = get_object_or_404(imp.linhas, pk=request.POST.get("linha_id"), situacao__in=[S.VALIDA, S.ERRO])
            linha.situacao = S.EXCLUIDO
            linha.dados = {}
            linha.save(update_fields=["situacao", "dados"])
            _atualizar_totais(imp)
            messages.success(request, "Linha removida da prévia.")
            return redirect("importacao:previa_encontros", pk=imp.pk)

        if acao == "editar":
            linha = get_object_or_404(imp.linhas, pk=request.POST.get("linha_id"), situacao__in=[S.VALIDA, S.ERRO])
            dados = linha.dados.copy()

            try:
                novo_numero = int(request.POST.get("numero", "").strip())
                if novo_numero < 1:
                    raise ValueError
            except ValueError:
                messages.error(request, "Informe um número de encontro válido (1 ou maior).")
                return redirect("importacao:previa_encontros", pk=imp.pk)

            nova_data_txt = request.POST.get("data", "").strip()
            try:
                nova_data = date.fromisoformat(nova_data_txt)
            except ValueError:
                messages.error(request, "Data do encontro inválida.")
                return redirect("importacao:previa_encontros", pk=imp.pk)

            aluno_id = dados.get("aluno_id")
            if not aluno_id:
                messages.error(request, "Linha sem aluno vinculado para validar número.")
                return redirect("importacao:previa_encontros", pk=imp.pk)

            ocupados = _numeros_ocupados_para_linha(imp, linha_excluida_id=linha.pk)
            if novo_numero in ocupados.get(aluno_id, set()):
                sugerido = services_encontros.proximo_numero_sugerido(aluno_id, ocupados)
                messages.error(
                    request,
                    f"O número {novo_numero} já está ocupado para este aluno. Sugestão coerente: nº {sugerido}.",
                )
                return redirect("importacao:previa_encontros", pk=imp.pk)

            presente = request.POST.get("presente") == "1"
            duracao = request.POST.get("duracao", "") if presente else ""
            comb_ant = request.POST.get("combinados_anteriores", "") if presente else ""
            temas = request.POST.getlist("temas") if presente else []
            enc = request.POST.get("encaminhamento") or Encontro.Encaminhamento.NAO
            motivo_enc = "" if enc == Encontro.Encaminhamento.NAO else request.POST.get("motivo_encaminhamento", "").strip()

            dados.update({
                "numero": novo_numero,
                "numero_sugerido": services_encontros.proximo_numero_sugerido(
                    aluno_id, {**ocupados, aluno_id: ocupados.get(aluno_id, set()) | {novo_numero}}
                ),
                "data": nova_data.isoformat(),
                "presente": presente,
                "duracao": duracao,
                "combinados_anteriores": comb_ant,
                "temas": temas,
                "combinados_proximo": request.POST.get("combinados_proximo", "").strip(),
                "encaminhamento": enc,
                "motivo_encaminhamento": motivo_enc,
                "observacoes": request.POST.get("observacoes", "").strip(),
            })

            linha.dados = dados
            linha.situacao = S.VALIDA
            linha.motivo = ""
            linha.save(update_fields=["dados", "situacao", "motivo"])
            _atualizar_totais(imp)
            messages.success(request, f"Linha {linha.numero_linha} atualizada para o encontro nº {novo_numero}.")
            return redirect("importacao:previa_encontros", pk=imp.pk)

        if acao == "confirmar":
            if not imp.linhas.filter(situacao=S.VALIDA).exists():
                messages.error(request, "Não existem encontros válidos para importar.")
                return redirect("importacao:previa_encontros", pk=imp.pk)
            services_encontros.confirmar_encontros(imp, request.user)
            return redirect("importacao:resultado_encontros", pk=imp.pk)

    ocupados = _numeros_ocupados_para_linha(imp)
    linhas_validas = list(imp.linhas.filter(situacao=S.VALIDA))
    linhas_erro = list(imp.linhas.filter(situacao=S.ERRO))

    for l in linhas_erro:
        aid = l.dados.get("aluno_id")
        if aid:
            l.dados["numero_sugerido"] = services_encontros.proximo_numero_sugerido(aid, ocupados)

    contexto = {
        "imp": imp,
        "validas": linhas_validas,
        "rejeitadas": linhas_erro,
        "com_aviso": imp.linhas.exclude(aviso="").exclude(situacao__in=[S.ERRO, S.EXCLUIDO]),
        "excluidas": imp.linhas.filter(situacao=S.EXCLUIDO).count(),
        "duracoes": Encontro.Duracao.choices,
        "combinados_choices": Encontro.Combinados.choices,
        "encaminhamentos": Encontro.Encaminhamento.choices,
        "temas_opcoes": TEMAS,
        "alunos_opcoes": Aluno.objects.order_by("nome").values("id", "nome", "ra"),
    }
    return render(request, "importacao/previa_encontros.html", contexto)


@protegida
def resultado_encontros(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    if imp.status == Importacao.Status.PREVIA:
        return redirect("importacao:previa_encontros", pk=imp.pk)
    contexto = {
        "imp": imp,
        "rejeitadas": imp.linhas.filter(situacao__in=[S.ERRO, S.REJEITADO]),
        "com_aviso": imp.linhas.exclude(aviso="").exclude(situacao__in=[S.ERRO, S.REJEITADO]),
    }
    return render(request, "importacao/resultado_encontros.html", contexto)