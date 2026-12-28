from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('igrejas', '0002_igreja_plano')]
    operations = [migrations.AddField(
        model_name='igreja', name='instagram',
        field=models.URLField(blank=True, max_length=255, help_text='Instagram público da igreja, usado no compartilhamento da Palavra do Dia.'),
    )]
