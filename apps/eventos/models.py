from django.db import models
from django.db.models import Q

from apps.core.models import TenantModel


class EventoQuerySet(models.QuerySet):
    def publicados(self):
        return self.filter(exibir_site=True).filter(
            ~Q(categoria='ESPECIAL') | Q(dispensado_confirmacoes=True)
            | Q(aprovacao_pastor=True, pagamento_taxa_confirmado=True)
        )


class Evento(TenantModel):
    CATEGORIA_CULTO = 'CULTO'
    CATEGORIA_REUNIAO = 'REUNIAO'
    CATEGORIA_EBD = 'EBD'
    CATEGORIA_CONFERENCIA = 'CONFERENCIA'
    CATEGORIA_RETIRO = 'RETIRO'
    CATEGORIA_JUVENTUDE = 'JUVENTUDE'
    CATEGORIA_HOMENS = 'HOMENS'
    CATEGORIA_MULHERES = 'MULHERES'
    CATEGORIA_MINISTERIO = 'MINISTERIO'
    CATEGORIA_ESPECIAL = 'ESPECIAL'
    CATEGORIA_OUTRO = 'OUTRO'

    CATEGORIA_CHOICES = [
        (CATEGORIA_CULTO, 'Culto'),
        (CATEGORIA_REUNIAO, 'Reunião'),
        (CATEGORIA_EBD, 'EBD'),
        (CATEGORIA_CONFERENCIA, 'Conferência'),
        (CATEGORIA_RETIRO, 'Retiro'),
        (CATEGORIA_JUVENTUDE, 'Juventude'),
        (CATEGORIA_HOMENS, 'Homens'),
        (CATEGORIA_MULHERES, 'Mulheres'),
        (CATEGORIA_MINISTERIO, 'Ministério'),
        (CATEGORIA_ESPECIAL, 'Evento Especial'),
        (CATEGORIA_OUTRO, 'Outro'),
    ]

    objects = EventoQuerySet.as_manager()

    aprovacao_pastor = models.BooleanField('Aprovação do pastor', default=False)
    pagamento_taxa_confirmado = models.BooleanField('Pagamento da taxa confirmado', default=False)
    dispensado_confirmacoes = models.BooleanField(default=False, editable=False)

    @property
    def confirmacoes_necessarias(self):
        return self.categoria == self.CATEGORIA_ESPECIAL and not self.dispensado_confirmacoes

    @property
    def status_publicacao(self):
        if not self.exibir_site:
            return 'Exibição pública desativada'
        if self.categoria == self.CATEGORIA_ESPECIAL and self.dispensado_confirmacoes:
            return 'Liberado: evento anterior à nova regra'
        if self.confirmacoes_necessarias:
            if not self.aprovacao_pastor and not self.pagamento_taxa_confirmado:
                return 'Aguardando aprovação do pastor e confirmação do pagamento'
            if not self.aprovacao_pastor:
                return 'Aguardando aprovação do pastor'
            if not self.pagamento_taxa_confirmado:
                return 'Aguardando confirmação do pagamento'
        return 'Liberado para exibição pública'

    titulo = models.CharField(max_length=150)
    descricao = models.TextField(blank=True)
    dirigente = models.CharField('Dirigente', max_length=255, blank=True, default='')
    pregador = models.CharField('Pregador', max_length=255, blank=True, default='')
    data = models.DateField()
    hora_inicio = models.TimeField(blank=True, null=True)
    hora_fim = models.TimeField(blank=True, null=True)
    local = models.CharField(max_length=150, blank=True)
    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default=CATEGORIA_OUTRO)
    observacoes = models.TextField(blank=True)
    exibir_site = models.BooleanField(default=True)
    destaque_site = models.BooleanField(default=False)
    imagem = models.ImageField(upload_to='eventos/', blank=True, null=True)
    imagem_mobile = models.ImageField(upload_to='eventos/mobile/', blank=True, null=True)

    class Meta:
        ordering = ('data', 'hora_inicio', 'titulo')
        verbose_name = 'Evento'
        verbose_name_plural = 'Eventos'

    def __str__(self):
        return self.titulo
