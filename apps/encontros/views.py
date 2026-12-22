import io
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from apps.alunos.models import Aluno
from apps.turmas.models import Serie
from apps.usuarios.auditoria import registrar_evento
from apps.usuarios.mixins import PerfilRequiredMixin
from apps.usuarios.models import RegistroAuditoria

from . import indicadores
from .forms import AgendamentoForm, EncontroForm
from .models import Agendamento, Encontro
from . import indicadores_orientacao


class EncontroListView(PerfilRequiredMixin, ListView):
    """Uma linha por aluno que já tem encontros."""

    permissao = "pode_ver_conteudo_pedagogico"
    model = Aluno
    template_name = "encontros/encontro_list.html"
    context_object_name = "alunos"
    paginate_by = 20

    def get_queryset(self):
        qs = (
            Aluno.objects
            .annotate(
                total=Count("encontros"),
                ultimo=Max("encontros__data"),
                ultimo_numero=Max("encontros__numero"),
            )
            .filter(total__gt=0)
            .order_by("nome")
        )
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(nome__icontains=q) | Q(ra__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "").strip()
        return ctx


class AlunoEncontrosView(PerfilRequiredMixin, DetailView):
    """Linha do tempo de encontros e combinados de um aluno (US-016 / US-023)."""

    permissao = "pode_ver_conteudo_pedagogico"
    model = Aluno
    template_name = "encontros/aluno_encontros.html"
    context_object_name = "aluno"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        encontros = self.object.encontros.select_related("registrado_por")

        de = parse_date(self.request.GET.get("de", ""))
        ate = parse_date(self.request.GET.get("ate", ""))
        if de:
            encontros = encontros.filter(data__gte=de)
        if ate:
            encontros = encontros.filter(data__lte=ate)

        ordem = self.request.GET.get("ordem", "desc")
        if ordem == "asc":
            encontros = encontros.order_by("data", "numero")
        else:
            ordem = "desc"
            encontros = encontros.order_by("-data", "-numero")

        C = Encontro.Combinados
        resumo = self.object.encontros.aggregate(
            total=Count("pk"),
            realizou=Count("pk", filter=Q(combinados_anteriores=C.REALIZOU)),
            parcial=Count("pk", filter=Q(combinados_anteriores=C.PARCIAL)),
            nao_realizou=Count("pk", filter=Q(combinados_anteriores=C.NAO_REALIZOU)),
            primeiro=Count("pk", filter=Q(combinados_anteriores=C.PRIMEIRO)),
            nao_informado=Count("pk", filter=Q(combinados_anteriores="")),
        )

        ctx.update({
            "encontros": encontros, "de": de, "ate": ate, "ordem": ordem,
            "adesao": resumo,
        })
        return ctx


class EncontroDetailView(PerfilRequiredMixin, DetailView):
    model = Encontro
    permissao = "pode_ver_conteudo_pedagogico"


class EncontroCreateView(PerfilRequiredMixin, CreateView):
    model = Encontro
    form_class = EncontroForm
    permissao = "pode_editar_encontros"

    def get_initial(self):
        initial = super().get_initial()
        initial["data"] = timezone.localdate()
        initial["presente"] = True
        aluno_id = self.request.GET.get("aluno", "")
        if aluno_id.isdigit():
            initial["aluno"] = aluno_id
        return initial

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        aluno_id = ctx["form"]["aluno"].value()
        aluno = Aluno.objects.filter(pk=aluno_id).first() if str(aluno_id or "").isdigit() else None
        ctx["aluno_sel"] = aluno
        ctx["numero_previsto"] = Encontro.proximo_numero(aluno) if aluno else ""
        ctx["series"] = Serie.objects.values_list("nome", flat=True)
        return ctx

    def form_valid(self, form):
        form.instance.registrado_por = self.request.user
        messages.success(self.request, "Encontro registrado com sucesso.")
        serie = self.request.POST.get("serie", "").strip()
        aluno = form.cleaned_data.get("aluno")
        if aluno and serie and not aluno.serie:
            aluno.serie = serie
            aluno.save(update_fields=["serie"])
        with transaction.atomic():
            resposta = super().form_valid(form)
            registrar_evento(
                self.request.user, RegistroAuditoria.Acao.ENCONTRO_CRIADO,
                objeto=f"Encontro nº {self.object.numero} · aluno #{self.object.aluno_id}",
            )
        return resposta

    def get_success_url(self):
        return reverse("encontros:aluno", args=[self.object.aluno_id])


class BuscarAlunoView(PerfilRequiredMixin, View):
    """JSON para o campo 'Buscar aluno ou RA' da tela de novo encontro."""

    permissao = "pode_editar_encontros"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        if len(q) < 1:
            return JsonResponse({"resultados": []})
        alunos = Aluno.objects.filter(Q(nome__istartswith=q) | Q(ra__istartswith=q)).order_by("nome")[:8]
        resultados = []
        for a in alunos:
            ultimo = a.encontros.order_by("-numero").first()
            resultados.append({
                "id": a.pk,
                "ra": a.ra or "",
                "nome": a.nome,
                "serie": a.serie,
                "numero": Encontro.proximo_numero(a),
                "ultimo_combinado": ultimo.combinados_proximo if ultimo else "",
            })
        return JsonResponse({"resultados": resultados})


class ExportarEncontrosView(PerfilRequiredMixin, View):
    """Planilha com todos os encontros: dado sensível, só para quem tem a permissão de exportar."""

    permissao = "pode_exportar_dados"

    def get(self, request):
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Registro Geral"

        cabecalho = [
            "RA",
            "Nome Completo",
            "Série",
            "Nº do Encontro",
            "Data",
            "Presença",
            "Duração",
            "Combinados do Encontro Anterior",
            "Tema Tratado",
            "Hábitos/Rotina",
            "Hobbies/Interesses",
            "Pontos Fortes",
            "Pontos Fracos",
            "Combinado(s) para o próximo encontro - sugestões",
            "Encaminhamento",
            "Motivo do Encaminhamento",
            "Carreira desejada",
            "Observações ",
            "Sabe utilizar o Plurall?",
        ]
        ws.append(cabecalho)

        qs = Encontro.objects.select_related("aluno").order_by("data", "aluno__nome", "numero")

        total = 0
        for enc in qs:
            total += 1
            duracao_txt = f"{enc.get_duracao_display()} min" if enc.duracao else ""
            plurall_txt = "" if enc.sabe_plurall is None else ("Sim" if enc.sabe_plurall else "Não")
            temas_txt = ", ".join(enc.temas or [])

            ws.append([
                enc.aluno.ra or "",
                enc.aluno.nome,
                enc.aluno.serie or "",
                enc.numero,
                enc.data,
                "Sim" if enc.presente else "Não",
                duracao_txt,
                enc.get_combinados_anteriores_display() if enc.combinados_anteriores else "",
                temas_txt,
                enc.habitos,
                enc.hobbies,
                enc.pontos_fortes,
                enc.pontos_fracos,
                enc.combinados_proximo,
                enc.get_encaminhamento_display(),
                enc.motivo_encaminhamento,
                enc.carreira_desejada,
                enc.observacoes,
                plurall_txt,
            ])

        for row in ws.iter_rows(min_row=2, min_col=5, max_col=5):
            for cell in row:
                cell.number_format = "DD/MM/YYYY"

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        registrar_evento(
            request.user, RegistroAuditoria.Acao.EXPORTADO,
            objeto=f"Planilha de encontros · {total} registros",
        )

        resposta = HttpResponse(
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resposta["Content-Disposition"] = 'attachment; filename="encontros_registro_geral.xlsx"'
        return resposta


class IndicadoresAcompanhamentoView(PerfilRequiredMixin, TemplateView):
    """US-028 · Indicadores de acompanhamento, com filtros de período e série (EN-06).

    Usa a permissão pode_ver_indicadores (Gestor, Coordenação, Orientador e Analista) e só mostra números
    agregados, então a Secretaria (sem a permissão) fica de fora, como manda a RN-14.
    """

    permissao = "pode_ver_indicadores"
    template_name = "encontros/indicadores.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        de = parse_date(self.request.GET.get("de", ""))
        ate = parse_date(self.request.GET.get("ate", ""))
        if de and ate and de > ate:
            messages.warning(self.request, "A data inicial era posterior à final; as datas foram invertidas.")
            de, ate = ate, de
        serie = self.request.GET.get("serie", "").strip()
        ctx.update({
            "de": de, "ate": ate, "serie": serie,
            "series": Serie.objects.values_list("nome", flat=True),
            "ind": indicadores.calcular(de=de, ate=ate, serie=serie),
        })
        return ctx

class IndicadoresOrientacaoView(PerfilRequiredMixin, TemplateView):
    """US-036 · Indicadores de encontros, orientações e adesão (coordenação). Só agregados (RN-14)."""

    permissao = "pode_ver_indicadores"
    template_name = "encontros/indicadores_orientacao.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        de = parse_date(self.request.GET.get("de", ""))
        ate = parse_date(self.request.GET.get("ate", ""))
        if de and ate and de > ate:
            messages.warning(self.request, "A data inicial era posterior à final; as datas foram invertidas.")
            de, ate = ate, de
        serie = self.request.GET.get("serie", "").strip()
        ctx.update({
            "de": de, "ate": ate, "serie": serie,
            "series": Serie.objects.values_list("nome", flat=True),
            "ind": indicadores_orientacao.calcular(de=de, ate=ate, serie=serie),
        })
        return ctx


class AgendamentoListView(PerfilRequiredMixin, ListView):
    permissao = "pode_ver_conteudo_pedagogico"
    model = Agendamento
    template_name = "encontros/agendamento_list.html"
    context_object_name = "agendamentos"
    paginate_by = 20

    def get_queryset(self):
        hoje = timezone.localdate()
        return Agendamento.objects.select_related("aluno").filter(inicio__date__gte=hoje, cancelado=False)


class AgendamentoCreateView(PerfilRequiredMixin, CreateView):
    permissao = "pode_agendar_encontros"
    model = Agendamento
    form_class = AgendamentoForm
    template_name = "encontros/agendamento_form.html"

    def get_initial(self):
        initial = super().get_initial()
        aluno_id = self.request.GET.get("aluno", "")
        if aluno_id.isdigit():
            initial["aluno"] = aluno_id
        return initial

    def form_valid(self, form):
        form.instance.criado_por = self.request.user
        messages.success(self.request, "Encontro online agendado.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("encontros:agendamentos")


class AgendamentoUpdateView(PerfilRequiredMixin, UpdateView):
    permissao = "pode_agendar_encontros"
    model = Agendamento
    form_class = AgendamentoForm
    template_name = "encontros/agendamento_form.html"

    def form_valid(self, form):
        messages.success(self.request, "Agendamento atualizado.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("encontros:agendamentos")
