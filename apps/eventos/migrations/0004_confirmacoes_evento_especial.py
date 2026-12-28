from django.db import migrations, models


def preservar_eventos_existentes(apps, schema_editor):
    # Existing events are exempt, without claiming pastor approval or payment.
    Evento = apps.get_model('eventos', 'Evento')
    Evento.objects.using(schema_editor.connection.alias).all().update(dispensado_confirmacoes=True)


class Migration(migrations.Migration):
    dependencies = [('eventos', '0003_evento_dirigente_pregador')]
    operations = [
        migrations.AddField(model_name='evento',name='aprovacao_pastor',field=models.BooleanField('Aprovação do pastor',default=False)),
        migrations.AddField(model_name='evento',name='pagamento_taxa_confirmado',field=models.BooleanField('Pagamento da taxa confirmado',default=False)),
        migrations.AddField(model_name='evento',name='dispensado_confirmacoes',field=models.BooleanField(default=False,editable=False)),
        migrations.RunPython(preservar_eventos_existentes,migrations.RunPython.noop),
    ]
