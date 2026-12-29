import csv
import io
from decimal import Decimal, InvalidOperation


def ler_csv(texto):
    """Retorna (disciplinas, notas, erros). Não grava nada."""
    linhas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    if not linhas:
        return [], [], ["Arquivo vazio."]
    cabecalho = [c.strip() for c in linhas[0]]
    disciplinas = cabecalho[1:]
    nomes = [d.casefold() for d in disciplinas]
    if (cabecalho[0].upper() != "RA" or not disciplinas or "" in disciplinas
            or len(set(nomes)) != len(nomes) or any(len(d) > 80 for d in disciplinas)):
        return [], [], ["Cabeçalho inválido. Use: RA;Disciplina 1;Disciplina 2"]

    notas, erros, vistos = [], [], set()
    for numero, linha in enumerate(linhas[1:], start=2):
        if not any(c.strip() for c in linha):
            continue
        ra = linha[0].strip()
        if len(linha) != len(cabecalho):
            erros.append(f"Linha {numero}: quantidade de colunas errada.")
        elif not ra or len(ra) > 20 or ra in vistos:
            erros.append(f"Linha {numero}: R.A. vazio, longo ou repetido.")
        else:
            vistos.add(ra)
            for disciplina, celula in zip(disciplinas, linha[1:]):
                celula = celula.strip().replace(",", ".")
                if not celula:
                    continue  # célula vazia não apaga nota já salva
                try:
                    valor = Decimal(celula)
                    valido = (valor.is_finite() and 0 <= valor <= 10
                              and valor == valor.quantize(Decimal("0.01")))
                except InvalidOperation:
                    valido = False
                if valido:
                    notas.append((ra, disciplina, valor))
                else:
                    erros.append(f"Linha {numero}, {disciplina}: nota inválida ({celula}).")
    if not notas and not erros:
        erros.append("Nenhuma nota preenchida.")
    return disciplinas, notas, erros
