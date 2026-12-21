"""Cria o acesso de vários alunos de uma vez e grava as senhas provisórias num CSV para entregar.

  python manage.py criar_acessos_alunos --por admin --csv senhas.csv [--unidade Centro]

O CSV tem senhas em texto: entregue e APAGUE o arquivo. Cada aluno recebe uma senha diferente.
Só roda com PERFIL_ALUNO_HABILITADO=True.
"""
import csv

from django.core.management.base import BaseCommand, CommandError

from apps.alunos.models import Aluno
from apps.usuarios import acesso_aluno
from apps.usuarios.models import Usuario


class Command(BaseCommand):
    help = "Cria o acesso (RA ou CPF + senha provisória) dos alunos que ainda não têm."

    def add_arguments(self, parser):
        parser.add_argument("--por", required=True, help="Usuário (administração/coordenação) que está criando os acessos")
        parser.add_argument("--csv", required=True, help="Arquivo onde gravar as senhas provisórias")
        parser.add_argument("--unidade", help="Só alunos desta unidade (ex.: Centro)")

    def handle(self, *args, **opcoes):
        if not acesso_aluno.habilitado():
            raise CommandError("PERFIL_ALUNO_HABILITADO está desligado (depende do EN-12). Nada foi criado.")
        try:
            autor = Usuario.objects.get(username=opcoes["por"])
        except Usuario.DoesNotExist:
            raise CommandError(f"Usuário {opcoes['por']} não existe.")
        if not autor.pode_gerenciar_acesso_aluno:
            raise CommandError(f"{autor.username} não tem permissão para criar acessos de alunos.")

        alunos = Aluno.objects.filter(usuario__isnull=True).order_by("nome")
        if opcoes.get("unidade"):
            alunos = alunos.filter(unidade=opcoes["unidade"])

        criados = pulados = 0
        with open(opcoes["csv"], "w", newline="", encoding="utf-8-sig") as arquivo:
            saida = csv.writer(arquivo, delimiter=";")
            saida.writerow(["Aluno", "Unidade", "Login (RA ou CPF)", "Senha provisória"])
            for aluno in alunos:
                try:
                    conta, senha = acesso_aluno.criar_acesso(aluno, autor)
                except acesso_aluno.ErroAcesso as erro:
                    pulados += 1
                    self.stderr.write(f"pulado: {aluno.nome} — {erro}")
                    continue
                saida.writerow([aluno.nome, aluno.unidade, conta.username, senha])
                criados += 1
        self.stdout.write(self.style.SUCCESS(f"{criados} acesso(s) criado(s), {pulados} pulado(s)."))
        self.stdout.write(self.style.WARNING(f"{opcoes['csv']} contém senhas: entregue e apague o arquivo."))
