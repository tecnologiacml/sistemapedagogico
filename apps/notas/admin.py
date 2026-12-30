from django.contrib import admin

from .models import Disciplina, ModeloTurma

admin.site.register(Disciplina)
admin.site.register(ModeloTurma, filter_horizontal=["disciplinas"])
