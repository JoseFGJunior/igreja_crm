from django.conf import settings
from django.db import models
from django.db.models import Q
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector


class SessaoAdministrativa(models.Model):
    class Tipo(models.TextChoices):
        ORDINARIA='ordinaria','Ordinária'
        EXTRAORDINARIA='extraordinaria','Extraordinária'
    class Situacao(models.TextChoices):
        AGENDADA='agendada','Agendada'
        REALIZADA='realizada','Realizada'
        AGUARDANDO='aguardando','Aguardando ata'
        FINALIZADA='finalizada','Finalizada'
        CANCELADA='cancelada','Cancelada'
    igreja=models.ForeignKey('igrejas.Igreja',on_delete=models.PROTECT)
    numero=models.PositiveIntegerField()
    ano=models.PositiveSmallIntegerField()
    data=models.DateField()
    horario=models.TimeField(null=True,blank=True)
    tipo=models.CharField(max_length=20,choices=Tipo.choices)
    presidente=models.CharField(max_length=255)
    primeira_secretaria=models.CharField(max_length=255)
    segunda_secretaria=models.CharField(max_length=255,blank=True)
    pauta_html=models.TextField()
    texto_busca=models.TextField()
    situacao=models.CharField(max_length=20,choices=Situacao.choices,default=Situacao.AGENDADA)
    motivo_cancelamento=models.TextField(blank=True)
    criado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    atualizado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    criado_em=models.DateTimeField(auto_now_add=True)
    atualizado_em=models.DateTimeField(auto_now=True)

    class Meta:
        ordering=['-data','-numero']
        default_permissions=('view',)
        permissions=[('gerir_sessao','Cadastrar e editar sessões e pautas'),('editar_ata','Importar e redigir atas'),
                     ('consultar_documento_ata','Consultar e baixar PDFs de atas'),('aprovar_ata','Aprovar atas e finalizar sessões'),
                     ('consultar_historico_ata','Consultar rascunhos e histórico de atas')]
        constraints=[models.UniqueConstraint(fields=['igreja','ano','numero'],name='sessao_numero_igreja_ano'),
                     models.CheckConstraint(condition=Q(numero__gt=0),name='sessao_numero_positivo')]
        indexes=[models.Index(fields=['igreja','data'],name='sessao_igreja_data'),models.Index(fields=['igreja','situacao'],name='sessao_igreja_situacao'),
                 GinIndex(SearchVector('texto_busca',config='portuguese'),name='sessao_busca_pt')]

    def __str__(self):return f'{self.numero}/{self.ano}'


class VersaoAta(models.Model):
    class Estado(models.TextChoices):
        RASCUNHO='rascunho','Rascunho'
        APROVADA='aprovada','Aprovada'
        SUBSTITUIDA='substituida','Substituída'
    sessao=models.ForeignKey(SessaoAdministrativa,on_delete=models.PROTECT,related_name='versoes')
    numero=models.PositiveIntegerField()
    origem=models.CharField(max_length=12,choices=[('importacao','Importação'),('redacao','Redação'),('audio','Gravação')])
    estado=models.CharField(max_length=12,choices=Estado.choices,default=Estado.RASCUNHO)
    conteudo_html=models.TextField(blank=True)
    texto_extraido=models.TextField(blank=True)
    texto_busca=models.TextField(blank=True)
    extracao_estado=models.CharField(max_length=15,default='concluido',choices=[('pendente','Pendente'),('processando','Processando'),('concluido','Concluído'),('revisao','Revisão necessária'),('falha','Falha')])
    extracao_erro=models.CharField(max_length=40,blank=True)
    justificativa=models.TextField(blank=True)
    criado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    atualizado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    aprovado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    aprovado_em=models.DateTimeField(null=True,blank=True)
    criado_em=models.DateTimeField(auto_now_add=True)
    atualizado_em=models.DateTimeField(auto_now=True)

    class Meta:
        ordering=['-numero']
        default_permissions=()
        constraints=[models.UniqueConstraint(fields=['sessao','numero'],name='ata_versao_numero'),
                     models.UniqueConstraint(fields=['sessao'],condition=Q(estado='aprovada'),name='ata_uma_oficial'),
                     models.CheckConstraint(condition=Q(numero__gt=0),name='ata_numero_positivo')]
        indexes=[GinIndex(SearchVector('texto_busca',config='portuguese'),name='ata_busca_pt')]


class DocumentoAta(models.Model):
    versao=models.ForeignKey(VersaoAta,on_delete=models.PROTECT,related_name='documentos')
    tipo=models.CharField(max_length=10,choices=[('original','Original'),('gerado','Gerado')])
    nome=models.CharField(max_length=255)
    mime_type=models.CharField(max_length=50,default='application/pdf')
    tamanho=models.PositiveIntegerField()
    sha256=models.CharField(max_length=64)
    criado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    criado_em=models.DateTimeField(auto_now_add=True)
    class Meta:
        default_permissions=()
        ordering=['-criado_em','-pk']


class ConteudoDocumentoAta(models.Model):
    documento=models.OneToOneField(DocumentoAta,on_delete=models.PROTECT,related_name='conteudo')
    dados=models.BinaryField()
    class Meta:default_permissions=()


class AuditoriaSessao(models.Model):
    igreja=models.ForeignKey('igrejas.Igreja',on_delete=models.PROTECT)
    sessao=models.ForeignKey(SessaoAdministrativa,on_delete=models.PROTECT,related_name='eventos_auditoria')
    versao=models.ForeignKey(VersaoAta,on_delete=models.PROTECT,null=True,blank=True)
    usuario=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    acao=models.CharField(max_length=40)
    metadados=models.JSONField(default=dict)
    criado_em=models.DateTimeField(auto_now_add=True)
    class Meta:
        default_permissions=()
        ordering=['-criado_em','-pk']
