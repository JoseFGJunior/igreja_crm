from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('membros', '0005_membro_autoriza_exibir_aniversario_site_membro_foto')]
    operations = [
        migrations.AddField(model_name='membro',name='data_conversao',field=models.DateField('Data de conversão',blank=True,null=True)),
    ]
