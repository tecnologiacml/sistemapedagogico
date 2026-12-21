"""Importação do RA a partir da planilha "Registro de Alunos (RA)".

Os alunos já estão no sistema (importados sem RA). Esta importação CASA cada linha da planilha
com um aluno e grava o RA. Só são considerados confiáveis: ID (= RA), Nome Completo e Série.

Regras:
- Critério principal: nome normalizado (sem acento, maiúsculo, sem espaços duplos).
- Nome repetido no sistema: desempata pela série (se ambos tiverem série). Se não resolver, vai para
  "ambíguos" e a pessoa vincula manualmente na prévia.
- Aluno que já tem outro RA, RA que já pertence a outro aluno, RA ou aluno repetido na planilha:
  vão para "conflitos" e NÃO são alterados sozinhos.
- Série, Bairro e Município só PREENCHEM o que estiver vazio no cadastro; nunca sobrescrevem.
- As demais colunas (responsáveis, contatos) são ignoradas.
"""
import logging
import re

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.alunos.models import Aluno
from apps.alunos.textos import maiusculo

from .models import Importacao, ImportacaoLinha
from .services import (
    ArquivoInvalido,
    LINHAS_MAXIMAS,
    _auditoria,
    _cabecalho,
    _codigo,
    chave_nome,
    ler_tabelas,
)

logger = logging.getLogger(__name__)

ALIAS_RA = {
    "ra": {"id", "ra", "r a", "registro do aluno", "registro do aluno ra", "codigo do aluno", "codigo aluno"},
    "nome": {"nome completo", "nome", "aluno", "nome do aluno"},
    "serie": {"serie", "ano serie", "serie ano"},
    "bairro": {"bairro"},
    "municipio": {"municipio", "cidade"},
}

# (campo do Aluno, chave em dados, rótulo)
CAMPOS_COMPLEMENTO = (
    ("serie", "serie", "Série"),
    ("bairro", "bairro", "Bairro"),
    ("cidade", "municipio", "Município"),
)

CATEGORIAS = {
    "invalido": "Linha inválida",
    "nao_encontrado": "Não encontrado",
    "ambiguo": "Ambíguo",
    "conflito": "Conflito",
}


def _campo_ra(h):
    for campo, apelidos in ALIAS_RA.items():
        if h in apelidos:
            return campo
    return None


def rotulo_linha(aba, numero):
    return f"aba {aba}, linha {numero}" if aba else f"linha {numero}"


# ---------- leitura ----------
def ler_arquivo_ra(nome_arquivo, conteudo):
    """Lê TODAS as abas (a planilha tem uma aba por unidade). Devolve ([(aba, linha, {campo: valor})], ignoradas)."""
    linhas, ignoradas = [], []
    for aba, cabecalho, brutas in ler_tabelas(nome_arquivo, conteudo, todas_abas=True):
        mapa = {}
        for idx, original in enumerate(cabecalho):
            campo = _campo_ra(_cabecalho(original))
            if campo and campo not in mapa.values():
                mapa[idx] = campo
            elif original.strip() and original.strip() not in ignoradas:
                ignoradas.append(original.strip())
        if "ra" not in mapa.values() or "nome" not in mapa.values():
            ignoradas.append(f'Aba "{aba}" ignorada (sem as colunas ID e Nome Completo)' if aba else "Arquivo sem ID/Nome")
            continue
        for numero, valores in brutas:
            linhas.append((aba, numero, {c: (valores[i] if i < len(valores) else "") for i, c in mapa.items()}))
            if len(linhas) > LINHAS_MAXIMAS:
                raise ArquivoInvalido(f"O arquivo tem mais de {LINHAS_MAXIMAS} linhas. Divida em arquivos menores.")
    if not linhas:
        raise ArquivoInvalido("Não encontrei linhas com ID (RA) e Nome Completo. Confira os cabeçalhos da planilha.")
    return linhas, ignoradas


# ---------- validação ----------
def validar_linha_ra(bruto):
    """(dados, erros). Padroniza em maiúsculas."""
    erros = []
    ra = _codigo(bruto.get("ra", ""))
    nome = maiusculo(bruto.get("nome", ""))
    d = {
        "ra": ra,
        "nome": nome[:255],
        "serie": maiusculo(bruto.get("serie", ""))[:50],
        "bairro": maiusculo(bruto.get("bairro", ""))[:255],
        "municipio": maiusculo(bruto.get("municipio", ""))[:255],
    }
    if not ra:
        erros.append("ID (RA) em branco")
    elif not re.fullmatch(r"[A-Za-z0-9._-]{1,50}", ra):
        erros.append("ID (RA) inválido (use só letras, números, ponto e hífen; até 50 caracteres)")
    if not nome:
        erros.append("Nome em branco")
    return d, erros


def casar_aluno(nome, serie, por_nome):
    """(aluno|None, categoria, mensagem). categoria só importa quando há problema."""
    candidatos = por_nome.get(chave_nome(nome), [])
    if not candidatos:
        return None, "nao_encontrado", "Aluno não encontrado no sistema (nenhum nome igual). Vincule manualmente ou remova a linha"
    if len(candidatos) == 1:
        return candidatos[0], "", ""
    if serie:
        mesma = [c for c in candidatos if c["serie"] and chave_nome(c["serie"]) == chave_nome(serie)]
        if len(mesma) == 1:
            return mesma[0], "", ""
    return None, "ambiguo", f"{len(candidatos)} alunos com este nome e a série não resolve. Vincule manualmente"


def conflitos_ra(aluno, ra, donos_do_ra, vistos_ra, vistos_aluno):
    """Confere se gravar `ra` neste `aluno` é seguro. Devolve (erros, categoria).

    donos_do_ra: {ra: {"id": ...}} do banco. vistos_ra / vistos_aluno: {valor: "aba X, linha N"} das linhas já aceitas.
    """
    erros = []
    dono = donos_do_ra.get(ra)
    if dono and dono["id"] != aluno["id"]:
        erros.append(f"O RA {ra} já está cadastrado para outro aluno (nº {dono['id']})")
    if aluno.get("ra") and aluno["ra"] != ra:
        erros.append(f"Este aluno já tem o RA {aluno['ra']}, diferente do informado ({ra}). Corrija no cadastro se for o caso")
    if ra in vistos_ra:
        erros.append(f"RA repetido na planilha (já aparece na {vistos_ra[ra]})")
    if aluno["id"] in vistos_aluno:
        erros.append(f"Este aluno já foi vinculado a outra linha ({vistos_aluno[aluno['id']]})")
    return erros, ("conflito" if erros else "")


def campos_a_preencher(aluno, d):
    """Rótulos dos campos que estão vazios no cadastro e vieram preenchidos na planilha."""
    return [rotulo for campo, chave, rotulo in CAMPOS_COMPLEMENTO if not aluno.get(campo) and d.get(chave)]


def donos_de_ra():
    return {a["ra"]: a for a in Aluno.objects.exclude(ra__isnull=True).exclude(ra="").values("id", "ra")}


def mapa_vistos(importacao, excluir_pk=None):
    """RAs e alunos das linhas VÁLIDAS da prévia (usado ao vincular manualmente)."""
    vistos_ra, vistos_aluno = {}, {}
    for outra in importacao.linhas.filter(situacao=ImportacaoLinha.Situacao.VALIDA):
        if excluir_pk and outra.pk == excluir_pk:
            continue
        rot = rotulo_linha(outra.dados.get("aba", ""), outra.numero_linha)
        if outra.dados.get("ra"):
            vistos_ra[outra.dados["ra"]] = rot
        if outra.dados.get("aluno_id"):
            vistos_aluno[outra.dados["aluno_id"]] = rot
    return vistos_ra, vistos_aluno


# ---------- análise (sem gravar) ----------
def analisar_ra(nome_arquivo, conteudo):
    linhas, ignoradas = ler_arquivo_ra(nome_arquivo, conteudo)

    alunos = list(Aluno.objects.values("id", "nome", "ra", "serie", "bairro", "cidade"))
    por_nome = {}
    for a in alunos:
        por_nome.setdefault(chave_nome(a["nome"]), []).append(a)
    donos = {a["ra"]: a for a in alunos if a["ra"]}

    vistos_ra, vistos_aluno = {}, {}
    resultado = []
    for aba, numero, bruto in linhas:
        d, erros = validar_linha_ra(bruto)
        avisos, categoria, aluno = [], ("invalido" if erros else ""), None

        if not erros:
            aluno, categoria, mensagem = casar_aluno(d["nome"], d["serie"], por_nome)
            if mensagem:
                erros.append(mensagem)
            else:
                erros, categoria = conflitos_ra(aluno, d["ra"], donos, vistos_ra, vistos_aluno)
                if not erros:
                    rot = rotulo_linha(aba, numero)
                    vistos_ra[d["ra"]] = rot
                    vistos_aluno[aluno["id"]] = rot
                    if aluno["ra"] == d["ra"]:
                        avisos.append("Aluno já tinha este RA; só serão completados campos vazios")

        d["aba"] = aba
        d["categoria"] = categoria
        d["aluno_id"] = aluno["id"] if aluno else None
        d["aluno_label"] = f"{aluno['nome']} (nº {aluno['id']})" if aluno else ""
        d["preencher"] = campos_a_preencher(aluno, d) if aluno and not erros else []
        resultado.append({
            "aba": aba, "numero": numero, "nome": d["nome"], "ra": d["ra"],
            "dados": d, "erros": erros, "avisos": avisos,
        })
    return resultado, ignoradas


@transaction.atomic
def criar_previa_ra(usuario, nome_arquivo, conteudo):
    resultado, ignoradas = analisar_ra(nome_arquivo, conteudo)
    imp = Importacao.objects.create(
        usuario=usuario, arquivo_nome=nome_arquivo[:255], unidade="",
        atualizar_existentes=True, colunas_ignoradas=", ".join(ignoradas),
        total_linhas=len(resultado),
    )
    S = ImportacaoLinha.Situacao
    novas = [
        ImportacaoLinha(
            importacao=imp, numero_linha=r["numero"], nome=r["nome"][:255], ra=r["ra"][:50],
            situacao=S.ERRO if r["erros"] else S.VALIDA,
            motivo="; ".join(r["erros"]), aviso="; ".join(r["avisos"]),
            dados={**r["dados"], "_tipo": "ra", "_acao": "atualizar"},
        )
        for r in resultado
    ]
    ImportacaoLinha.objects.bulk_create(novas)
    imp.total_erros = sum(1 for r in resultado if r["erros"])
    imp.total_validas = imp.total_linhas - imp.total_erros
    imp.save(update_fields=["total_erros", "total_validas"])
    return imp


# ---------- gravação ----------
def gravar_linha_ra(d, usuario):
    aluno = Aluno.objects.select_for_update().get(pk=d["aluno_id"])
    ra = d["ra"]
    if aluno.ra and aluno.ra != ra:
        raise ValidationError(f"O aluno já tem o RA {aluno.ra}.")
    if Aluno.objects.filter(ra=ra).exclude(pk=aluno.pk).exists():
        raise ValidationError(f"O RA {ra} já pertence a outro aluno.")

    aluno.ra = ra
    for campo, chave, _rotulo in CAMPOS_COMPLEMENTO:
        if not getattr(aluno, campo) and d.get(chave):  # só completa o que está vazio
            setattr(aluno, campo, d[chave])
    extra = {}
    _auditoria(extra, usuario, criando=False)
    for chave, valor in extra.items():
        setattr(aluno, chave, valor)
    aluno.save()
    return aluno


def confirmar_ra(importacao, usuario):
    travou = Importacao.objects.filter(pk=importacao.pk, status=Importacao.Status.PREVIA).update(
        status=Importacao.Status.PROCESSANDO
    )
    if not travou:
        return False

    S = ImportacaoLinha.Situacao
    atualizados = falhas = 0
    for linha in importacao.linhas.filter(situacao=S.VALIDA).order_by("id"):
        try:
            with transaction.atomic():
                aluno = gravar_linha_ra(linha.dados, usuario)
        except Exception as exc:  # noqa: BLE001 - isola só esta linha
            logger.warning("Falha ao gravar RA da linha %s: %s", linha.numero_linha, exc)
            linha.situacao = S.REJEITADO
            linha.motivo = str(exc.messages[0] if isinstance(exc, ValidationError) else "Erro ao gravar no banco de dados")
            falhas += 1
        else:
            linha.situacao = S.ATUALIZADO
            linha.aluno = aluno
            atualizados += 1
        linha.dados = {}
        linha.save(update_fields=["situacao", "motivo", "aluno", "dados"])

    importacao.qtd_criados = 0
    importacao.qtd_atualizados = atualizados
    importacao.qtd_rejeitados = importacao.total_erros + falhas
    importacao.status = Importacao.Status.CONCLUIDA
    importacao.concluido_em = timezone.now()
    importacao.save()
    return True