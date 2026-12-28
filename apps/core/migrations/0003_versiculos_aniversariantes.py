import uuid
import django.db.models.deletion
from django.db import migrations,models

VERSES = [{'ordem': 1, 'referencia': 'Salmos 46:1', 'texto': 'Deus é nosso refúgio e fortaleza, um socorro bem presente na angústia.'}, {'ordem': 2, 'referencia': 'Salmos 23:1', 'texto': 'O SENHOR é meu pastor, nada me faltará.'}, {'ordem': 3, 'referencia': 'Salmos 121:2', 'texto': 'Meu socorro vem do SENHOR, que fez o céu e a terra.'}, {'ordem': 4, 'referencia': 'Isaías 40:29', 'texto': 'Ele dá força ao cansado, e multiplica as forças daquele que não tem vigor.'}, {'ordem': 5, 'referencia': 'Salmos 56:3', 'texto': 'Quando eu temer, confiarei em ti.'}, {'ordem': 6, 'referencia': 'Salmos 31:24', 'texto': 'Esforçai-vos, e que vosso coração seja encorajado, todos vós que esperais no SENHOR.'}, {'ordem': 7, 'referencia': 'Salmos 37:5', 'texto': 'Entrega teu caminho ao SENHOR; confia nele, e ele agirá,'}, {'ordem': 8, 'referencia': 'Lamentações 3:25', 'texto': 'O SENHOR é bom para os que nele esperam, para a alma que o busca.'}, {'ordem': 9, 'referencia': 'Salmos 62:5', 'texto': 'Tu, porém, ó minha alma, espera em silêncio somente em Deus; porque ele é minha esperança.'}, {'ordem': 10, 'referencia': 'Salmos 125:1', 'texto': 'Os que confiam no SENHOR são como o monte Sião, que não se abala, mas permanece para sempre.'}]

def seed(apps,schema_editor):
    Verse=apps.get_model('core','VersiculoAniversario')
    for row in VERSES:Verse.objects.using(schema_editor.connection.alias).create(**row)

class Migration(migrations.Migration):
    dependencies=[('core','0002_mensagemaniversario')]
    operations=[
        migrations.CreateModel(name='VersiculoAniversario',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('ordem',models.PositiveSmallIntegerField(unique=True)),('referencia',models.CharField(max_length=120)),('texto',models.TextField())],options={'ordering':['ordem']}),
        migrations.CreateModel(name='SequenciaVersiculoAniversario',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('ultima_ordem',models.PositiveSmallIntegerField(default=0)),
            ('igreja',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,to='igrejas.igreja'))]),
        migrations.CreateModel(name='MensagemAniversariantesGerada',fields=[
            ('id',models.UUIDField(default=uuid.uuid4,editable=False,primary_key=True,serialize=False)),
            ('pedido',models.UUIDField()),('versiculo_texto',models.TextField()),('versiculo_referencia',models.CharField(max_length=120)),
            ('periodo',models.CharField(max_length=10)),('referencia',models.DateField()),('inicio',models.DateField()),('fim',models.DateField()),
            ('aniversariantes',models.JSONField(default=list)),('criado_em',models.DateTimeField(auto_now_add=True)),
            ('igreja',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='igrejas.igreja')),
            ('versiculo',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='core.versiculoaniversario'))],
            options={'constraints':[models.UniqueConstraint(fields=('igreja','pedido'),name='aniversario_pedido_unico')]}),
        migrations.RunPython(seed,migrations.RunPython.noop)
    ]
