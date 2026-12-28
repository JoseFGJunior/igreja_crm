import django.db.models.deletion
from django.db import migrations, models
from django.db.models.functions import Lower


def grupos_iniciais(apps, schema_editor):
    Igreja=apps.get_model('igrejas','Igreja'); Grupo=apps.get_model('membros','GrupoMembro')
    alias=schema_editor.connection.alias
    for igreja_id in Igreja.objects.using(alias).values_list('pk',flat=True).iterator():
        Grupo.objects.using(alias).bulk_create([Grupo(igreja_id=igreja_id,nome=nome) for nome in ('Homens','Mulheres','Crianças','Jovens','Boa Idade')],ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies=[('membros','0007_membro_status_novo_convertido')]
    operations=[
        migrations.CreateModel(name='GrupoMembro',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('created_at',models.DateTimeField(auto_now_add=True)),('updated_at',models.DateTimeField(auto_now=True)),('nome',models.CharField('Nome',max_length=80)),('ativo',models.BooleanField('Ativo',default=True)),('igreja',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='igrejas.igreja'))],options={'ordering':('nome','id'),'verbose_name':'Grupo de membros','verbose_name_plural':'Grupos de membros','constraints':[models.UniqueConstraint(Lower('nome'),'igreja',name='unique_grupo_membro_igreja_nome')]}),
        migrations.AddField(model_name='membro',name='grupo',field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='membros',to='membros.grupomembro',verbose_name='Grupo')),
        migrations.RunPython(grupos_iniciais,migrations.RunPython.noop),
    ]
