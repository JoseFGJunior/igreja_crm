from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('mobile', '0010_carregar_palavras_biblicas')]
    operations = [migrations.AddField(
        model_name='acessoapp', name='evento_id',
        field=models.UUIDField(blank=True, editable=False, null=True, unique=True),
    )]
