from django.db import migrations,models
import django.db.models.deletion
from zoneinfo import ZoneInfo

def backfill(apps,schema_editor):
    db=schema_editor.connection.alias
    Progresso=apps.get_model('mobile','ProgressoBiblico')
    Atividade=apps.get_model('mobile','AtividadeBiblica')
    for row in Progresso.objects.using(db).all().iterator():
        Atividade.objects.using(db).get_or_create(aluno_id=row.aluno_id,licao_id=row.licao_id,
            data=row.concluido_em.astimezone(ZoneInfo('America/Sao_Paulo')).date(),
            defaults={'primeiro_em':row.concluido_em,'ultimo_em':row.concluido_em,'concluida_em':row.concluido_em,'historico':True})

class Migration(migrations.Migration):
    dependencies=[('mobile','0015_modulos_restauracao_criador')]
    operations=[
        migrations.CreateModel(name='AtividadeBiblica',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('aluno',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='atividades_estudo',to='mobile.alunobiblico')),('licao',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='mobile.licaobiblica')),('data',models.DateField(db_index=True)),('primeiro_em',models.DateTimeField()),('ultimo_em',models.DateTimeField(db_index=True)),('concluida_em',models.DateTimeField(null=True,blank=True)),('historico',models.BooleanField(default=False))],options={}),
        migrations.CreateModel(name='EncontroBiblico',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('igreja',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='igrejas.igreja')),('curso',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='mobile.cursobiblico')),('titulo',models.CharField(max_length=150)),('inicio',models.DateTimeField(db_index=True)),('modalidade',models.CharField(max_length=12,choices=[('presencial','Presencial'),('online','Online')],default='presencial')),('criado_por',models.ForeignKey(on_delete=django.db.models.deletion.SET_NULL,null=True,to='accounts.usuario')),('criado_em',models.DateTimeField(auto_now_add=True))],options={'ordering': ['-inicio', '-id']}),
        migrations.CreateModel(name='PresencaBiblica',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('encontro',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='presencas',to='mobile.encontrobiblico')),('aluno',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='mobile.alunobiblico')),('situacao',models.CharField(max_length=12,choices=[('pendente','Não informado'),('presente','Presente'),('falta','Falta'),('justificada','Ausência justificada')],default='pendente')),('atualizado_por',models.ForeignKey(on_delete=django.db.models.deletion.SET_NULL,null=True,to='accounts.usuario')),('atualizado_em',models.DateTimeField(auto_now=True))],options={}),
        migrations.AddConstraint(model_name='atividadebiblica',constraint=models.UniqueConstraint(fields=['aluno','licao','data'],name='escola_atividade_dia_unica')),
        migrations.AddConstraint(model_name='presencabiblica',constraint=models.UniqueConstraint(fields=['encontro','aluno'],name='escola_presenca_unica')),
        migrations.RunPython(backfill,migrations.RunPython.noop)
    ]
