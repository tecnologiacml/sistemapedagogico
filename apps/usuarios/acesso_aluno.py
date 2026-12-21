"""Conta de acesso do aluno (US-048, parte de acesso): login por RA ou CPF e senha provisória.

Regras:
- Cada aluno tem uma senha provisória DIFERENTE, gerada pelo sistema e mostrada uma só vez.
- Ao entrar com ela, o aluno é obrigado a criar a própria senha (precisa_trocar_senha).
- Só funciona com PERFIL_ALUNO_HABILITADO=True (depende do consentimento dos responsáveis, EN-12).
"""

import re
import secrets

from django.conf import settings
from django.db import transaction

from .auditoria import dados_iniciais, registrar, snapshot
from .models import RegistroAuditoria, Usuario

# Sem caracteres que se confundem (0/O, 1/l/I) para ler e digitar sem erro.
ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
TAMANHO_SENHA = 8


class ErroAcesso(Exception):
    """Problema que a pessoa pode resolver (mensagem já em português)."""


def habilitado():
    return bool(getattr(settings, "PERFIL_ALUNO_HABILITADO", False))


def gerar_senha_provisoria(tamanho=TAMANHO_SENHA):
    return "".join(secrets.choice(ALFABETO) for _ in range(tamanho))


def login_do_aluno(aluno):
    """O que o aluno digita para entrar: o RA (ou, se não houver RA, o CPF)."""
    return (aluno.ra or aluno.cpf or "").strip()


def _exigir_habilitado():
    if not habilitado():
        raise ErroAcesso(
            "O acesso de alunos ainda não está habilitado. Ele depende da aprovação da direção e do "
            "consentimento dos responsáveis (EN-12)."
        )


def _email_da_conta(aluno, login):
    """Usa o e-mail do cadastro, se houver e estiver livre (assim o 'esqueci minha senha' funciona)."""
    email = (aluno.email or "").strip().lower()
    if email and not Usuario.objects.filter(email__iexact=email).exists():
        return email
    return f"{login.lower()}@aluno.invalid"  # sem e-mail real: a coordenação gera nova senha provisória


def criar_acesso(aluno, feito_por):
    """Cria a conta do aluno. Devolve (usuario, senha_provisoria)."""
    _exigir_habilitado()
    if aluno.usuario_id:
        raise ErroAcesso("Este aluno já tem acesso.")
    login = login_do_aluno(aluno)
    if not login:
        raise ErroAcesso("Cadastre o RA ou o CPF do aluno antes de criar o acesso.")
    if not re.fullmatch(r"[\w.@+-]+", login):
        raise ErroAcesso("O RA deste aluno tem caracteres que não servem como login. Corrija o RA no cadastro.")
    if Usuario.objects.filter(username__iexact=login).exists():
        raise ErroAcesso(f"Já existe uma conta com o login {login}. Confira o cadastro do aluno.")

    partes = aluno.nome.split()
    senha = gerar_senha_provisoria()
    with transaction.atomic():
        conta = Usuario(
            username=login,
            first_name=(partes[0] if partes else login)[:150],
            last_name=" ".join(partes[1:])[:150],
            email=_email_da_conta(aluno, login),
            perfil=Usuario.Perfil.ALUNO,
            precisa_trocar_senha=True,
        )
        conta.set_password(senha)
        conta.save()
        aluno.usuario = conta
        aluno.save(update_fields=["usuario"])
        registrar(conta, feito_por, RegistroAuditoria.Acao.CRIADO, dados_iniciais(snapshot(conta)))
    return conta, senha


def nova_senha_provisoria(aluno, feito_por):
    """Gera outra senha provisória (esqueci a senha). A anterior deixa de valer. Devolve (usuario, senha)."""
    _exigir_habilitado()
    conta = aluno.usuario
    if conta is None:
        raise ErroAcesso("Este aluno ainda não tem acesso. Crie o acesso primeiro.")
    senha = gerar_senha_provisoria()
    with transaction.atomic():
        conta.set_password(senha)
        conta.precisa_trocar_senha = True
        conta.save(update_fields=["password", "precisa_trocar_senha"])
        registrar(conta, feito_por, RegistroAuditoria.Acao.SENHA_REDEFINIDA)
    return conta, senha


def definir_situacao(aluno, feito_por, ativo):
    conta = aluno.usuario
    if conta is None:
        raise ErroAcesso("Este aluno ainda não tem acesso.")
    if conta.is_active == ativo:
        return conta
    antes = snapshot(conta)
    conta.is_active = ativo
    conta.save(update_fields=["is_active"])
    from .auditoria import diferencas

    registrar(conta, feito_por, RegistroAuditoria.Acao.ALTERADO, diferencas(antes, snapshot(conta)))
    return conta
