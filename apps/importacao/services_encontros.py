import csv
import io
import logging
import re
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.alunos.models import Aluno
from apps.encontros.models import TEMAS, Encontro

from .models import Importacao, ImportacaoLinha
from .services import (
    ArquivoInvalido,
    FORMATOS_DATA,
    LINHAS_MAXIMAS,
    TAMANHO_MAXIMO,
    _cabecalho,
    _codigo,
    _data,
    chave_nome,
    sem_acento,
)

logger = logging.getLogger(__name__)

ALIAS_ENCONTRO = {
    "ra": {"ra", "r a", "id aluno", "codigo aluno", "registro do aluno", "registro do aluno ra"},
    "nome": {"nome completo", "aluno", "nome", "nome do aluno"},
    "serie": {"serie", "ano serie", "serie ano"},
    "numero": {"n do encontro", "no do encontro", "numero do encontro", "n encontro", "encontro"},
    "data": {"data", "data do encontro", "data encontro", "data realizada"},
    "presente": {"presenca", "presente", "compareceu", "status"},
    "duracao": {"duracao", "duracao do encontro"},
    "combinados_anteriores": {
        "combinados do encontro anterior",
        "combinados anteriores",
        "combinado anterior",
    },
    "temas": {"tema tratado", "temas tratados", "temas", "tema"},
    "combinados_proximo": {
        "combinado s para o proximo encontro sugestoes",
        "combinados para o proximo encontro",
        "combinado proximo encontro",
        "combinados proximo",
    },
    "habitos": {"habitos rotina", "habitos e rotina", "habitos", "rotina"},
    "hobbies": {"hobbies interesses", "hobbies e interesses", "hobbies", "interesses"},
    "pontos_fortes": {"pontos fortes", "ponto forte"},
    "pontos_fracos": {"pontos fracos", "ponto fraco"},
    "carreira_desejada": {"carreira desejada", "carreira"},
    "encaminhamento": {"encaminhamento"},
    "motivo_encaminhamento": {"motivo do encaminhamento", "motivo encaminhamento"},
    "observacoes": {"observacoes", "observacao", "obs"},
    "sabe_plurall": {"sabe utilizar o plurall", "sabe usar o plurall", "plurall"},
}


def _campo_encontro(h):
    for campo, apelidos in ALIAS_ENCONTRO.items():
        if h in apelidos:
            return campo
    return None


def _normalizar_celula(valor):
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().strftime("%d/%m/%Y")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _ler_xlsx(conteudo):
    try:
        import openpyxl
    except ImportError as exc:
        raise ArquivoInvalido("Suporte a .xlsx requer a biblioteca openpyxl instalada no servidor.") from exc

    try:
        wb = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True)
    except Exception as exc:
        raise ArquivoInvalido("Não foi possível abrir a planilha .xlsx. Verifique se o arquivo não está corrompido.") from exc

    nome_aba = "Registro Geral" if "Registro Geral" in wb.sheetnames else wb.sheetnames[0]
    ws = wb[nome_aba]

    rows_iter = ws.iter_rows(values_only=True)
    cabecalho = next(rows_iter, None)
    if not cabecalho:
        raise ArquivoInvalido("A planilha está vazia.")

    mapa, ignoradas = {}, []
    for idx, original in enumerate(cabecalho):
        rotulo = _normalizar_celula(original)
        h = _cabecalho(rotulo)
        campo = _campo_encontro(h)
        if campo and campo not in mapa.values():
            mapa[idx] = campo
        elif rotulo:
            ignoradas.append(rotulo)

    linhas = []
    for num_linha, bruta in enumerate(rows_iter, start=2):
        valores_str = [_normalizar_celula(v) for v in bruta]
        if not any(valores_str):
            continue
        valores = {campo: (valores_str[idx] if idx < len(valores_str) else "") for idx, campo in mapa.items()}
        linhas.append((num_linha, valores))
        if len(linhas) > LINHAS_MAXIMAS:
            raise ArquivoInvalido(f"O arquivo tem mais de {LINHAS_MAXIMAS} linhas. Divida em arquivos menores.")

    if not linhas:
        raise ArquivoInvalido("A planilha tem cabeçalho, mas nenhuma linha de encontro.")
    return linhas, ignoradas


def _ler_csv(conteudo):
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            texto = conteudo.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ArquivoInvalido("Não foi possível ler os caracteres do arquivo. Salve como CSV UTF-8.")

    if not texto.strip():
        raise ArquivoInvalido("O arquivo está vazio.")
    primeira = texto.splitlines()[0]
    delimitador = max((";", ",", "\t"), key=primeira.count)
    if primeira.count(delimitador) == 0:
        raise ArquivoInvalido("Não encontrei colunas. Confira se o arquivo tem cabeçalho.")

    leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
    cabecalho = next(leitor, None)
    if not cabecalho:
        raise ArquivoInvalido("O arquivo está vazio.")

    mapa, ignoradas = {}, []
    for idx, original in enumerate(cabecalho):
        h = _cabecalho(original)
        campo = _campo_encontro(h)
        if campo and campo not in mapa.values():
            mapa[idx] = campo
        elif original.strip():
            ignoradas.append(original.strip())

    linhas = []
    for bruta in leitor:
        if not any(c.strip() for c in bruta):
            continue
        valores = {campo: (bruta[idx].strip() if idx < len(bruta) else "") for idx, campo in mapa.items()}
        linhas.append((leitor.line_num, valores))
        if len(linhas) > LINHAS_MAXIMAS:
            raise ArquivoInvalido(f"O arquivo tem mais de {LINHAS_MAXIMAS} linhas. Divida em arquivos menores.")

    if not linhas:
        raise ArquivoInvalido("O arquivo tem cabeçalho, mas nenhuma linha de encontro.")
    return linhas, ignoradas


def ler_arquivo_encontros(nome_arquivo, conteudo):
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo passa de 5 MB.")
    if nome_arquivo.lower().endswith(".xlsx"):
        return _ler_xlsx(conteudo)
    return _ler_csv(conteudo)


def _numero_encontro(texto):
    limpo = _codigo(texto)
    if not limpo:
        return None, None
    try:
        n = int(float(limpo))
    except ValueError:
        return None, "Nº do encontro inválido"
    if n < 1:
        return None, "Nº do encontro deve ser maior ou igual a 1"
    return n, None


def _presente(texto):
    t = sem_acento(texto or "").strip().lower()
    if not t:
        return True, None
    if t in {"sim", "s", "true", "1", "presente", "realizado"}:
        return True, None
    if t in {"nao", "não", "n", "false", "0", "ausente", "falta"}:
        return False, None
    return True, f'Presença "{texto}" não reconhecida (assumido "Sim")'


def _duracao(texto):
    t = sem_acento(texto or "").strip().lower().replace("min", "").replace(" ", "")
    if not t:
        return "", None
    mapa = {
        "<20": Encontro.Duracao.MENOS_20,
        "menosde20": Encontro.Duracao.MENOS_20,
        "20-25": Encontro.Duracao.DE_20_A_25,
        "20a25": Encontro.Duracao.DE_20_A_25,
        "25-30": Encontro.Duracao.DE_25_A_30,
        "25a30": Encontro.Duracao.DE_25_A_30,
        ">30": Encontro.Duracao.MAIS_30,
        "maisde30": Encontro.Duracao.MAIS_30,
    }
    if t in mapa:
        return mapa[t], None
    return "", f'Duração "{texto}" não reconhecida'


def _combinados_anteriores(texto):
    t = sem_acento(texto or "").strip().lower()
    if not t:
        return "", None
    if "1" in t or "primeiro" in t:
        return Encontro.Combinados.PRIMEIRO, None
    if "nao" in t:
        return Encontro.Combinados.NAO_REALIZOU, None
    if "parcial" in t:
        return Encontro.Combinados.PARCIAL, None
    if "realiz" in t or "sim" in t:
        return Encontro.Combinados.REALIZOU, None
    return "", f'Combinados anteriores "{texto}" não reconhecidos'


def _temas(texto):
    if not (texto or "").strip():
        return [], []
    temas_oficiais = {sem_acento(item).lower(): item for item in TEMAS}
    partes = [p.strip() for p in re.split(r"[,;]+", texto) if p.strip()]
    validos, ignorados = [], []
    for p in partes:
        achado = temas_oficiais.get(sem_acento(p).lower())
        if achado:
            if achado not in validos:
                validos.append(achado)
        else:
            ignorados.append(p)
    avisos = []
    if ignorados:
        avisos.append("Temas não cadastrados ignorados: " + ", ".join(ignorados))
    return validos, avisos


def _encaminhamento(texto):
    t = sem_acento(texto or "").strip().lower()
    if not t or t in {"nao", "não", "nenhum", "-"}:
        return Encontro.Encaminhamento.NAO, None
    if "psicolog" in t:
        return Encontro.Encaminhamento.PSICOLOGO, None
    return Encontro.Encaminhamento.OUTRO, f'Encaminhamento "{texto}" mapeado para "Outro"'


def _plurall(texto):
    t = sem_acento(texto or "").strip().lower()
    if not t:
        return None, None
    if t in {"sim", "s", "true", "1"}:
        return True, None
    if t in {"nao", "não", "n", "false", "0"}:
        return False, None
    return None, f'Valor de Plurall "{texto}" não reconhecido'


def proximo_numero_sugerido(aluno_id, numeros_ocupados_por_aluno):
    ocupados = numeros_ocupados_por_aluno.get(aluno_id, set())
    candidato = 1
    while candidato in ocupados:
        candidato += 1
    return candidato


def validar_linha_encontro(bruto, alunos_por_ra, alunos_por_nome):
    erros, avisos, d = [], [], {}

    ra = _codigo(bruto.get("ra", ""))
    nome = re.sub(r"\s+", " ", bruto.get("nome", "")).strip()
    d["ra"] = ra
    d["nome"] = nome

    aluno = None
    if ra:
        aluno = alunos_por_ra.get(ra)
    if not aluno and nome:
        candidatos = alunos_por_nome.get(chave_nome(nome), [])
        if len(candidatos) == 1:
            aluno = candidatos[0]
            if ra:
                avisos.append("Aluno localizado pelo nome completo (RA não encontrado)")
        elif len(candidatos) > 1:
            erros.append("Mais de um aluno encontrado com este nome; informe o RA para identificar")

    if not aluno:
        erros.append("Aluno não encontrado no sistema (verifique RA ou Nome Completo)")

    d["aluno_id"] = aluno["id"] if aluno else None
    d["aluno_label"] = f"{aluno['nome']} (RA {aluno['ra'] or '—'})" if aluno else (nome or ra or "—")

    data_txt = bruto.get("data", "")
    dt, prob_data = _data(data_txt)
    if not data_txt.strip():
        erros.append("Data do encontro em branco")
    elif prob_data:
        erros.append(f"Data do encontro inválida: {prob_data}")
    d["data"] = dt.isoformat() if dt else ""

    num, prob_num = _numero_encontro(bruto.get("numero", ""))
    if prob_num:
        erros.append(prob_num)
    d["numero"] = num
    d["numero_sugerido"] = num

    presente, aviso_pres = _presente(bruto.get("presente", ""))
    if aviso_pres:
        avisos.append(aviso_pres)
    d["presente"] = presente

    duracao, aviso_dur = _duracao(bruto.get("duracao", ""))
    if aviso_dur:
        avisos.append(aviso_dur)

    comb_ant, aviso_comb = _combinados_anteriores(bruto.get("combinados_anteriores", ""))
    if aviso_comb:
        avisos.append(aviso_comb)

    temas, avisos_temas = _temas(bruto.get("temas", ""))
    avisos.extend(avisos_temas)

    if presente:
        d["duracao"] = duracao or Encontro.Duracao.DE_20_A_25
        d["combinados_anteriores"] = comb_ant
        d["temas"] = temas
    else:
        d["duracao"] = ""
        d["temas"] = []
        d["combinados_anteriores"] = "" if comb_ant == Encontro.Combinados.PRIMEIRO else comb_ant

    enc, aviso_enc = _encaminhamento(bruto.get("encaminhamento", ""))
    if aviso_enc:
        avisos.append(aviso_enc)
    d["encaminhamento"] = enc
    motivo_enc = (bruto.get("motivo_encaminhamento") or "").strip()[:255]
    d["motivo_encaminhamento"] = "" if enc == Encontro.Encaminhamento.NAO else motivo_enc

    plurall, aviso_plurall = _plurall(bruto.get("sabe_plurall", ""))
    if aviso_plurall:
        avisos.append(aviso_plurall)
    d["sabe_plurall"] = plurall

    d["combinados_proximo"] = (bruto.get("combinados_proximo") or "").strip()
    d["habitos"] = (bruto.get("habitos") or "").strip()[:255]
    d["hobbies"] = (bruto.get("hobbies") or "").strip()[:255]
    d["pontos_fortes"] = (bruto.get("pontos_fortes") or "").strip()[:255]
    d["pontos_fracos"] = (bruto.get("pontos_fracos") or "").strip()[:255]
    d["carreira_desejada"] = (bruto.get("carreira_desejada") or "").strip()[:255]
    d["observacoes"] = (bruto.get("observacoes") or "").strip()

    return d, erros, avisos


def analisar_encontros(nome_arquivo, conteudo):
    linhas, ignoradas = ler_arquivo_encontros(nome_arquivo, conteudo)

    alunos = list(Aluno.objects.values("id", "nome", "ra"))
    alunos_por_ra = {a["ra"]: a for a in alunos if a["ra"]}
    alunos_por_nome = {}
    for a in alunos:
        alunos_por_nome.setdefault(chave_nome(a["nome"]), []).append(a)

    # Números já existentes no banco por aluno
    ocupados_por_aluno = {}
    for row in Encontro.objects.values("aluno_id", "numero"):
        ocupados_por_aluno.setdefault(row["aluno_id"], set()).add(row["numero"])

    resultado = []
    for numero_linha, bruto in linhas:
        d, erros, avisos = validar_linha_encontro(bruto, alunos_por_ra, alunos_por_nome)
        aluno_id = d.get("aluno_id")

        if aluno_id:
            sugerido = proximo_numero_sugerido(aluno_id, ocupados_por_aluno)
            d["numero_sugerido"] = sugerido

            if d["numero"] is None:
                d["numero"] = sugerido
                avisos.append(f"Nº do encontro não informado; sugerido nº {sugerido}")
            elif d["numero"] in ocupados_por_aluno.get(aluno_id, set()):
                erros.append(
                    f"Já existe encontro nº {d['numero']} para este aluno. "
                    f"Edite a linha para usar o nº {sugerido} (sugerido) ou outro número livre."
                )

            if not erros:
                ocupados_por_aluno.setdefault(aluno_id, set()).add(d["numero"])

        resultado.append({
            "numero_linha": numero_linha,
            "nome": d["aluno_label"],
            "ra": d["ra"],
            "dados": d,
            "erros": erros,
            "avisos": avisos,
        })

    return resultado, ignoradas


@transaction.atomic
def criar_previa_encontros(usuario, nome_arquivo, conteudo):
    resultado, ignoradas = analisar_encontros(nome_arquivo, conteudo)
    unidade_padrao = Aluno.Unidade.values[0] if Aluno.Unidade.values else ""

    imp = Importacao.objects.create(
        usuario=usuario,
        arquivo_nome=nome_arquivo[:255],
        unidade=unidade_padrao,
        atualizar_existentes=False,
        colunas_ignoradas=", ".join(ignoradas),
        total_linhas=len(resultado),
    )

    novas = []
    for r in resultado:
        com_erro = bool(r["erros"])
        novas.append(
            ImportacaoLinha(
                importacao=imp,
                numero_linha=r["numero_linha"],
                nome=r["nome"][:255],
                ra=r["ra"][:50],
                situacao=ImportacaoLinha.Situacao.ERRO if com_erro else ImportacaoLinha.Situacao.VALIDA,
                motivo="; ".join(r["erros"]),
                aviso="; ".join(r["avisos"]),
                dados={**r["dados"], "_tipo": "encontro", "_acao": "criar"},
            )
        )

    ImportacaoLinha.objects.bulk_create(novas)
    imp.total_erros = sum(1 for r in resultado if r["erros"])
    imp.total_validas = imp.total_linhas - imp.total_erros
    imp.save(update_fields=["total_erros", "total_validas"])
    return imp


def gravar_linha_encontro(d, usuario):
    aluno = Aluno.objects.get(pk=d["aluno_id"])
    numero = int(d["numero"])
    if Encontro.objects.filter(aluno=aluno, numero=numero).exists():
        raise ValidationError(f"Já existe encontro nº {numero} para o aluno {aluno}.")

    encontro = Encontro(
        aluno=aluno,
        numero=numero,
        data=date.fromisoformat(d["data"]),
        presente=bool(d.get("presente", True)),
        duracao=d.get("duracao") or "",
        combinados_anteriores=d.get("combinados_anteriores") or "",
        temas=list(d.get("temas") or []),
        combinados_proximo=d.get("combinados_proximo") or "",
        habitos=d.get("habitos") or "",
        hobbies=d.get("hobbies") or "",
        pontos_fortes=d.get("pontos_fortes") or "",
        pontos_fracos=d.get("pontos_fracos") or "",
        carreira_desejada=d.get("carreira_desejada") or "",
        sabe_plurall=d.get("sabe_plurall"),
        encaminhamento=d.get("encaminhamento") or Encontro.Encaminhamento.NAO,
        motivo_encaminhamento=d.get("motivo_encaminhamento") or "",
        observacoes=d.get("observacoes") or "",
        registrado_por=usuario,
    )
    encontro.full_clean()
    encontro.save()
    return encontro


def confirmar_encontros(importacao, usuario):
    travou = Importacao.objects.filter(pk=importacao.pk, status=Importacao.Status.PREVIA).update(
        status=Importacao.Status.PROCESSANDO
    )
    if not travou:
        return False

    S = ImportacaoLinha.Situacao
    criados = falhas = 0
    for linha in importacao.linhas.filter(situacao=S.VALIDA).order_by("numero_linha"):
        try:
            with transaction.atomic():
                gravar_linha_encontro(linha.dados, usuario)
            linha.situacao = S.CRIADO
            linha.dados = {}
            linha.save(update_fields=["situacao", "dados"])
            criados += 1
        except Exception as exc:
            logger.warning("Falha ao gravar encontro da linha %s: %s", linha.numero_linha, exc)
            linha.situacao = S.REJEITADO
            linha.motivo = str(exc)
            linha.dados = {}
            linha.save(update_fields=["situacao", "motivo", "dados"])
            falhas += 1

    importacao.status = Importacao.Status.CONCLUIDA
    importacao.concluido_em = timezone.now()
    importacao.qtd_criados = criados
    importacao.qtd_atualizados = 0
    importacao.qtd_rejeitados = falhas
    importacao.save(
        update_fields=["status", "concluido_em", "qtd_criados", "qtd_atualizados", "qtd_rejeitados"]
    )
    return True