from django.db import migrations, models

import re


# Match explicit role labels, including the older single-line/no-colon formats.
LABEL = re.compile(r'\b(dirigente|pregador)(?:[ \t]+da[ \t]+noite)?[ \t]*(?::[ \t]*|(?=[^\W\d_]))', re.IGNORECASE)


def separar_responsaveis(descricao):
    texto = descricao or ''
    matches = list(LABEL.finditer(texto))
    dados = {'dirigente': '', 'pregador': ''}
    spans = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(texto)
        for sep in ('\n', '\r', ';', '|'):
            found = texto.find(sep, match.end(), end)
            if found >= 0:
                end = min(end, found)
        value = texto[match.end():end].strip(' \t,;|')
        key = match.group(1).lower()
        if len(value) <= 255 and not dados[key]:
            dados[key] = value
            spans.append((match.start(), end))
    for start, end in reversed(spans):
        texto = texto[:start] + texto[end:]
    descricao_publica = '\n'.join(line.strip(' \t,;|') for line in texto.splitlines() if line.strip(' \t,;|'))
    return dados, descricao_publica


def preencher(apps, schema_editor):
    Evento = apps.get_model('eventos', 'Evento')
    alias = schema_editor.connection.alias
    for evento in Evento.objects.using(alias).exclude(descricao='').iterator():
        dados, _ = separar_responsaveis(evento.descricao)
        updates = {key: value for key, value in dados.items() if value and not getattr(evento, key)}
        if updates:
            Evento.objects.using(alias).filter(pk=evento.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [('eventos', '0002_evento_destaque_site_evento_exibir_site_and_more')]
    operations = [
        migrations.AddField(model_name='evento', name='dirigente', field=models.CharField('Dirigente', max_length=255, blank=True, default='')),
        migrations.AddField(model_name='evento', name='pregador', field=models.CharField('Pregador', max_length=255, blank=True, default='')),
        migrations.RunPython(preencher, migrations.RunPython.noop),
    ]
