from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .auditoria import registrar_evento
from .models import RegistroAuditoria

A = RegistroAuditoria.Acao


@receiver(user_logged_in)
def ao_entrar(sender, request, user, **kwargs):
    registrar_evento(user, A.LOGIN)


@receiver(user_logged_out)
def ao_sair(sender, request, user, **kwargs):
    if user is not None and getattr(user, "pk", None):
        registrar_evento(user, A.LOGOUT)


@receiver(user_login_failed)
def ao_falhar(sender, credentials, request=None, **kwargs):
    digitado = str(credentials.get("username") or credentials.get("email") or "")
    registrar_evento(
        None, A.LOGIN_FALHOU,
        resultado=RegistroAuditoria.Resultado.NEGADO,
        autor_texto=digitado,
    )