from django.db import migrations, models
import django.db.models.deletion
from django.db.models import Min, Max


def preserve_enrollments(apps, schema_editor):
    Progresso = apps.get_model('mobile','ProgressoBiblico')
    Inscricao = apps.get_model('mobile','InscricaoBiblica')
    db = schema_editor.connection.alias
    rows = Progresso.objects.using(db).values('aluno_id','licao__modulo__curso_id').annotate(primeira=Min('concluido_em'),ultima=Max('concluido_em'))
    for row in rows.iterator():
        enrollment, _ = Inscricao.objects.using(db).get_or_create(aluno_id=row['aluno_id'],curso_id=row['licao__modulo__curso_id'])
        Inscricao.objects.using(db).filter(pk=enrollment.pk).update(inscrito_em=row['primeira'],iniciado_em=row['primeira'],ultima_atividade_em=row['ultima'])


class Migration(migrations.Migration):
    dependencies = [('mobile','0013_primeiro_curso')]
    operations = [
        migrations.AddField(model_name='alunobiblico',name='telefone',field=models.CharField(max_length=20,default='',blank=True)),
        migrations.AddField(model_name='alunobiblico',name='ultimo_acesso_em',field=models.DateTimeField(null=True,blank=True)),
        migrations.CreateModel(name='InscricaoBiblica',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('inscrito_em',models.DateTimeField(auto_now_add=True)),
            ('iniciado_em',models.DateTimeField(null=True,blank=True)),
            ('ultima_atividade_em',models.DateTimeField(null=True,blank=True)),
            ('aluno',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='inscricoes',to='mobile.alunobiblico')),
            ('curso',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='inscricoes',to='mobile.cursobiblico')),
        ]),
        migrations.AddConstraint(model_name='inscricaobiblica',constraint=models.UniqueConstraint(fields=['aluno','curso'],name='escola_inscricao_unica')),
        migrations.RunPython(preserve_enrollments,migrations.RunPython.noop),
    ]
