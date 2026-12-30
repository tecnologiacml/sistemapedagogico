import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook
from unittest.mock import patch

from .boletim import ler_boletim
from .models import Nota

LINHAS = [
    ["Componente Curricular", "1º", "2º", "Média 1º Semestre", "Rec", "3º", "4º", "RF"],
    ["", "Nota", "Nota", "Atual", "", "Nota", "Nota", "Nota"],
    ["ARTE", "9,4", "0", "4,7", "", "", "", ""],
    ["Total :", "", "", "", "", "", "", ""],
]
CSV = "\n".join(";".join(l) for l in LINHAS).encode("cp1252")

@patch("apps.notas.boletim.erros_matricula", new=lambda *args: [])

class BoletimTests(TestCase):
    def test_csv_xlsx_e_html(self):
        livro = Workbook()
        for linha in LINHAS:
            livro.active.append(linha)
        xlsx = io.BytesIO()
        livro.save(xlsx)
        html = "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in LINHAS) + "</table>"
        for bruto in [CSV, xlsx.getvalue(), html.encode()]:
            _, notas, erros = ler_boletim(bruto)
            self.assertEqual(erros, [])
            self.assertEqual(notas, [["ARTE", "1º BIMESTRE", "9.40"], ["ARTE", "2º BIMESTRE", "0.00"]])

    def test_cabecalho_sem_mesclagem(self):
        linhas = [["Componente Curricular", "Notas", "RF"], ["1º", "2º", "Média"],
                  ["Nota", "Nota", "Atual", "Rec", "Após rec", "Nota", "Nota", "Atual", "Rec", "Após"],
                  ["ARTE", "9,4", "", "9", "5", "9", "7", "8", "8", "", "8", "", "8", "X", "1"]]
        html = "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas) + "</table>"
        _, notas, erros = ler_boletim(html.encode())
        self.assertEqual(erros, [])
        self.assertEqual([p for _, p, _ in notas],
                         ["1º BIMESTRE", "1º SEMESTRE REC", "3º BIMESTRE", "4º BIMESTRE"])

    def test_infantil_com_e_sem_mesclagem(self):
        falta = ["", "", "", "1", "1"]
        mesclado = [["Disciplina", "Nota", "", "", "", "", "Nota Final", "Faltas"],
                    ["Disciplina", "1º", "2º", "3º", "4º", "Média", "Nota Final",
                     "1º", "2º", "3º", "4º", "Total"]]
        solto = [["Disciplina", "Nota", "Nota Final", "Faltas"], mesclado[1][1:6] + mesclado[1][7:]]
        for cabecalho in [mesclado, solto]:
            for nota, esperado in [("", []), ("8", [["CORPO", "1º BIMESTRE", "8.00"]])]:
                linhas = cabecalho + [["CORPO", nota, "", "", "", "0,00", "0,0"] + falta]
                texto = "\n".join(";".join(l) for l in linhas)
                _, notas, erros = ler_boletim(texto.encode())
                self.assertEqual(notas, esperado)
                self.assertEqual(bool(erros), not esperado)

    def test_so_grava_apos_confirmar(self):
        User = get_user_model()
        usuario = User.objects.create(**{"email": "b@x.com", User.USERNAME_FIELD: "b@x.com",
                                         "perfil": "secretaria"})
        self.client.force_login(usuario)
        r = self.client.post(reverse("notas:boletim"), {
            "ano": 2026, "turma": "1A", "ra": "1",
            "arquivo": SimpleUploadedFile("b.csv", CSV)})
        self.assertFalse(Nota.objects.exists())
        self.client.post(reverse("notas:boletim"), {"confirmar": "", "token": r.context["token"]})
        self.assertEqual(Nota.objects.count(), 2)
