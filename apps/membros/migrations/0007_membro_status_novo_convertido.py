from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('membros', '0006_membro_data_conversao')]
    operations = [
        migrations.AlterField(model_name='membro',name='status',field=models.CharField(max_length=20,default='MEMBRO',choices=[('MEMBRO','Membro'),('CONGREGADO','Congregado'),('NOVO_CONVERTIDO','Novo convertido'),('VISITANTE','Visitante'),('INATIVO','Inativo')])),
    ]
