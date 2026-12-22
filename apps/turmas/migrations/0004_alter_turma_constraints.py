from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('turmas', '0003_serie_nivel'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='turma',
            name='turma_unica_por_unidade_ano_nome',
        ),
        migrations.AddConstraint(
            model_name='turma',
            constraint=models.UniqueConstraint(fields=('unidade', 'ano_letivo', 'serie', 'turno', 'nome'), name='turma_unica_por_unidade_ano_serie_turno_nome', violation_error_message='Já existe esta turma nesta unidade, ano letivo, série e turno.'),
        ),
    ]
