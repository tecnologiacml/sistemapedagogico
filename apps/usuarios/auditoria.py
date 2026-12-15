"""Registro de auditoria: contas de usuário (US-003) e operações críticas (US-042)."""

from .models import RegistroAuditoria, Usuario

CAMPOS = [
    ("first_name", "Nome"),
    ("last_name", "Sobrenome"),
    ("email", "E-mail"),
    ("perfil", "Perfil"),
    ("is_active", "Pode entrar no sistema"),
    ("is_staff", "Acesso ao Django Admin"),
    ("is_superuser", "Superusuário"),
    ("permissoes_extras", "Liberações extras"),
]
_BOOLEANOS = {"is_active", "is_staff", "is_superuser"}


def _valor(usuario, campo):
    v = getattr(usuario, campo)
    if campo == "perfil":
        return dict(Usuario.Perfil.choices).get(v, v)
    if campo in _BOOLEANOS:
        return "Sim" if v else "Não"
    if campo == "permissoes_extras":
        nomes = [Usuario.FUNCIONALIDADES[c] for c in (v or []) if c in Usuario.FUNCIONALIDADES]
        return ", ".join(nomes) or "nenhuma"
    return v or "—"


def snapshot(usuario):
    """Foto dos campos auditados, em texto legível."""
    return {campo: _valor(usuario, campo) for campo, _ in CAMPOS}


def diferencas(antes, depois):
    return [
        {"campo": rotulo, "antes": antes[campo], "depois": depois[campo]}
        for campo, rotulo in CAMPOS
        if antes[campo] != depois[campo]
    ]


def dados_iniciais(depois):
    return [{"campo": rotulo, "antes": "", "depois": depois[campo]} for campo, rotulo in CAMPOS]


def registrar(alvo, feito_por, acao, alteracoes=None):
    """Evento sobre uma conta de usuário."""
    autor = feito_por if getattr(feito_por, "pk", None) else None
    return RegistroAuditoria.objects.create(
        alvo=alvo,
        alvo_username=alvo.username,
        feito_por=autor,
        feito_por_username=autor.username if autor else "",
        acao=acao,
        alteracoes=alteracoes or [],
    )


def registrar_evento(feito_por, acao, objeto="", alteracoes=None,
                     resultado=RegistroAuditoria.Resultado.SUCESSO, autor_texto=""):
    """Evento que não é sobre uma conta (aluno, encontro, importação, exportação, acesso...).

    `objeto` leva só identificadores (ex.: "Aluno #12"), nunca conteúdo pedagógico nem dado pessoal.
    `autor_texto` é para quando não há usuário (ex.: tentativa de entrada que falhou).
    """
    autor = feito_por if getattr(feito_por, "pk", None) else None
    return RegistroAuditoria.objects.create(
        alvo=None,
        alvo_username="",
        objeto=objeto[:200],
        feito_por=autor,
        feito_por_username=(autor.username if autor else autor_texto)[:150],
        acao=acao,
        resultado=resultado,
        alteracoes=alteracoes or [],
    )