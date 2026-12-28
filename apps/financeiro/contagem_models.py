from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from apps.core.models import TenantModel

CEDULAS=(2,5,10,20,50,100,200)


class ContagemArrecadacao(TenantModel):
    CONFIRMADA='CONFIRMADA'
    CANCELADA='CANCELADA'
    data_arrecadacao=models.DateField('Data da arrecadação')
    conferido_por=models.CharField('Conferido por',max_length=500)
    observacoes=models.TextField('Observações',blank=True)
    for cedula in CEDULAS:
        locals()[f'quantidade_{cedula}']=models.PositiveIntegerField(default=0)
    del cedula
    valor_total=models.DecimalField(max_digits=12,decimal_places=2)
    chave_idempotencia=models.UUIDField(editable=False)
    responsavel=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='contagens_arrecadacao')
    responsavel_nome=models.CharField(max_length=500)
    lancamento_financeiro=models.OneToOneField('financeiro.LancamentoFinanceiro',on_delete=models.PROTECT,null=True,blank=True,related_name='contagem_arrecadacao')
    numero_lancamento=models.PositiveBigIntegerField(editable=False)
    dados_lancamento=models.JSONField(default=dict,editable=False)
    status=models.CharField(max_length=10,choices=[(CONFIRMADA,'Confirmada'),(CANCELADA,'Cancelada')],default=CONFIRMADA)
    cancelado_em=models.DateTimeField(null=True,blank=True)
    cancelado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='contagens_canceladas')
    motivo_cancelamento=models.TextField(blank=True)

    class Meta:
        ordering=('-data_arrecadacao','-id')
        verbose_name='Contagem de dízimos e ofertas'
        verbose_name_plural='Contagens de dízimos e ofertas'
        constraints=[
            models.UniqueConstraint(fields=('igreja','chave_idempotencia'),name='contagem_idempotencia_igreja'),
            models.CheckConstraint(condition=Q(valor_total__gt=0),name='contagem_total_positivo'),
            models.CheckConstraint(condition=(Q(status='CONFIRMADA',lancamento_financeiro__isnull=False,cancelado_em__isnull=True,cancelado_por__isnull=True,motivo_cancelamento='')| (Q(status='CANCELADA',lancamento_financeiro__isnull=True,cancelado_em__isnull=False,cancelado_por__isnull=False)&~Q(motivo_cancelamento=''))),name='contagem_situacao_consistente'),
        ]
        indexes=[models.Index(fields=('igreja','data_arrecadacao'),name='contagem_igreja_data_idx')]

    @property
    def linhas(self):
        return [{'valor':valor,'quantidade':getattr(self,f'quantidade_{valor}'),'subtotal':Decimal(valor)*getattr(self,f'quantidade_{valor}')} for valor in CEDULAS]

    @property
    def total_cedulas(self):
        return sum(getattr(self,f'quantidade_{valor}') for valor in CEDULAS)

    def save(self,*args,**kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError('Contagens confirmadas são imutáveis. Utilize o cancelamento autorizado.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Contagens não podem ser excluídas. Utilize o cancelamento autorizado.')
