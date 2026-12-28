import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q

class GravacaoSessao(models.Model):
    class Estado(models.TextChoices):
        FILA='fila','Na fila'
        TRANSCREVENDO='transcrevendo','Transcrevendo'
        PREPARANDO='preparando','Preparando ata'
        REVISAO='revisao','Aguardando revisão'
        FALHA='falha','Não foi possível concluir'
        CANCELADA='cancelada','Cancelada'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    sessao=models.ForeignKey('core.SessaoAdministrativa',on_delete=models.PROTECT,related_name='gravacoes')
    pedido=models.UUIDField()
    nome=models.CharField(max_length=255)
    caminho=models.CharField(max_length=50,unique=True)
    tamanho=models.PositiveBigIntegerField()
    sha256=models.CharField(max_length=64)
    mime_type=models.CharField(max_length=40)
    duracao=models.FloatField()
    estado=models.CharField(max_length=20,choices=Estado.choices,default=Estado.FILA)
    progresso=models.PositiveSmallIntegerField(default=0)
    tentativas=models.PositiveSmallIntegerField(default=0)
    erro_codigo=models.CharField(max_length=40,blank=True)
    justificativa=models.TextField(blank=True)
    sessao_atualizada_em=models.DateTimeField()
    lease_token=models.UUIDField(null=True,blank=True)
    heartbeat=models.DateTimeField(null=True,blank=True)
    versao=models.OneToOneField('core.VersaoAta',on_delete=models.PROTECT,null=True,blank=True,related_name='gravacao_origem')
    criado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    criado_em=models.DateTimeField(auto_now_add=True)
    atualizado_em=models.DateTimeField(auto_now=True)
    concluido_em=models.DateTimeField(null=True,blank=True)
    class Meta:
        default_permissions=()
        ordering=['-criado_em']
        constraints=[models.UniqueConstraint(fields=['sessao','pedido'],name='gravacao_pedido_unico'),
            models.CheckConstraint(condition=Q(duracao__gt=0),name='gravacao_duracao_positiva'),
            models.CheckConstraint(condition=Q(progresso__lte=100),name='gravacao_progresso_limite')]
        indexes=[models.Index(fields=['estado','criado_em'],name='gravacao_fila_data')]

class TranscricaoSessao(models.Model):
    gravacao=models.OneToOneField(GravacaoSessao,on_delete=models.PROTECT,related_name='transcricao')
    texto=models.TextField(blank=True)
    segmentos=models.JSONField(default=list)
    avisos=models.JSONField(default=list)
    concluida=models.BooleanField(default=False)
    atualizado_em=models.DateTimeField(auto_now=True)
    class Meta:default_permissions=()
