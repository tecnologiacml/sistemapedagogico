"""Padronização de texto: tudo em MAIÚSCULAS, sem espaços repetidos."""


def maiusculo(valor):
    """Converte para maiúsculas e remove espaços extras. Valores que não são texto passam direto."""
    if not isinstance(valor, str):
        return valor
    return " ".join(valor.split()).upper()