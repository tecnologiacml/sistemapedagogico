"""Login do aluno com RA ou CPF (o login normal por nome de usuário continua valendo para os demais)."""

import re

from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

from .models import Usuario


class LoginPorRaOuCpfBackend(ModelBackend):
    """Procura o aluno pelo RA ou pelo CPF (com ou sem pontuação) e confere a senha da conta dele.

    Só alunos com conta de acesso são encontrados; o CPF nunca identifica outro tipo de usuário.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        from apps.alunos.models import Aluno

        if not username or password is None:
            return None
        texto = username.strip()
        filtro = Q(ra__iexact=texto)
        digitos = re.sub(r"\D", "", texto)
        if len(digitos) == 11:
            filtro |= Q(cpf=digitos)

        alunos = list(Aluno.objects.filter(filtro, usuario__isnull=False).select_related("usuario")[:2])
        if len(alunos) != 1:  # nenhum, ou ambíguo: não entra
            Usuario().set_password(password)  # gasta o mesmo tempo, para não revelar se o RA existe
            return None
        conta = alunos[0].usuario
        if conta.check_password(password) and self.user_can_authenticate(conta):
            return conta
        return None
