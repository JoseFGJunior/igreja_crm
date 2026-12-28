import django.db.models.deletion
from django.conf import settings
from django.db import migrations,models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies=[('financeiro','0004_lancamentofinanceiro_data_emissao_and_more'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(
        name='ContagemArrecadacao',
        fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('data_arrecadacao',models.DateField('Data da arrecadação')),
            ('conferido_por',models.CharField('Conferido por',max_length=500)),
            ('observacoes',models.TextField('Observações',blank=True)),
            *[(f'quantidade_{valor}',models.PositiveIntegerField(default=0)) for valor in (2,5,10,20,50,100,200)],
            ('valor_total',models.DecimalField(max_digits=12,decimal_places=2)),
            ('chave_idempotencia',models.UUIDField(editable=False)),
            ('responsavel_nome',models.CharField(max_length=500)),
            ('numero_lancamento',models.PositiveBigIntegerField(editable=False)),
            ('dados_lancamento',models.JSONField(default=dict,editable=False)),
            ('status',models.CharField(max_length=10,choices=[('CONFIRMADA','Confirmada'),('CANCELADA','Cancelada')],default='CONFIRMADA')),
            ('cancelado_em',models.DateTimeField(null=True,blank=True)),
            ('motivo_cancelamento',models.TextField(blank=True)),
            ('igreja',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='igrejas.igreja')),
            ('responsavel',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='contagens_arrecadacao',to=settings.AUTH_USER_MODEL)),
            ('cancelado_por',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='contagens_canceladas',to=settings.AUTH_USER_MODEL)),
            ('lancamento_financeiro',models.OneToOneField(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='contagem_arrecadacao',to='financeiro.lancamentofinanceiro')),
        ],
        options={
            'ordering':('-data_arrecadacao','-id'),
            'verbose_name':'Contagem de dízimos e ofertas',
            'verbose_name_plural':'Contagens de dízimos e ofertas',
            'indexes':[models.Index(fields=['igreja','data_arrecadacao'],name='contagem_igreja_data_idx')],
            'constraints':[
                models.UniqueConstraint(fields=('igreja','chave_idempotencia'),name='contagem_idempotencia_igreja'),
                models.CheckConstraint(condition=Q(valor_total__gt=0),name='contagem_total_positivo'),
                models.CheckConstraint(condition=(Q(status='CONFIRMADA',lancamento_financeiro__isnull=False,cancelado_em__isnull=True,cancelado_por__isnull=True,motivo_cancelamento='')|(Q(status='CANCELADA',lancamento_financeiro__isnull=True,cancelado_em__isnull=False,cancelado_por__isnull=False)&~Q(motivo_cancelamento=''))),name='contagem_situacao_consistente'),
            ],
        },
    )]
