from django.contrib import admin

from .models import Intervencao


@admin.register(Intervencao)
class IntervencaoAdmin(admin.ModelAdmin):
    list_display = ("estudante", "tutor", "analista", "data_prevista", "situacao", "unidade")
    list_filter = ("situacao", "unidade")
    search_fields = ("estudante__nome", "estudante__ra")