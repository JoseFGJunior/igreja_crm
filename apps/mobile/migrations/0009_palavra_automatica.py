from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [('mobile', '0008_acessoapp')]
    operations = [
        migrations.AddField(
            model_name='configuracaoapp', name='palavra_automatica_inicio',
            field=models.DateField(default=timezone.localdate),
        ),
        migrations.CreateModel(
            name='MensagemBiblicaDiaria',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ordem', models.PositiveSmallIntegerField(unique=True)),
                ('tema', models.CharField(max_length=20, choices=[('MOTIVACAO', 'Motivação'), ('ESPERANCA', 'Esperança'), ('CONSOLO', 'Consolo')])),
                ('titulo', models.CharField(max_length=200)),
                ('referencia_biblica', models.CharField(max_length=255)),
                ('texto_biblico', models.TextField()),
                ('reflexao', models.TextField()),
                ('aplicacao', models.TextField()),
                ('oracao', models.TextField()),
            ],
            options={
                'ordering': ('ordem',), 'verbose_name': 'Mensagem bíblica automática',
                'verbose_name_plural': 'Mensagens bíblicas automáticas',
                'constraints': [models.CheckConstraint(condition=models.Q(ordem__gte=1, ordem__lte=1095), name='mobile_mensagem_ordem_1_1095')],
            },
        ),
    ]
