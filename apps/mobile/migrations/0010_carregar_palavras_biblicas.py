import hashlib
import json
from pathlib import Path
from django.db import migrations

CATALOGUE_SHA256 = 'dd3b571d14b323b1f2efbf5d1fb4a8fc0ffd0a02ab26f2502e61a51c1b299ece'


def carregar(apps, schema_editor):
    source = Path(__file__).resolve().parent.parent / 'data' / 'palavras_1095.json'
    content = source.read_bytes()
    if hashlib.sha256(content).hexdigest() != CATALOGUE_SHA256:
        raise ValueError('Catálogo bíblico não corresponde à versão revisada.')
    rows = json.loads(content)
    if len(rows) != 1095 or [row['ordem'] for row in rows] != list(range(1, 1096)):
        raise ValueError('O catálogo deve conter exatamente 1.095 posições contínuas.')
    model = apps.get_model('mobile', 'MensagemBiblicaDiaria')
    model.objects.using(schema_editor.connection.alias).bulk_create([model(**row) for row in rows])


def reverter(apps, schema_editor):
    apps.get_model('mobile', 'MensagemBiblicaDiaria').objects.using(schema_editor.connection.alias).all().delete()


class Migration(migrations.Migration):
    dependencies = [('mobile', '0009_palavra_automatica')]
    operations = [migrations.RunPython(carregar, reverter)]
