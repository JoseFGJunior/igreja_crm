from django.db import models

from apps.core.models import TenantModel


class RegistroVoluntario(TenantModel):
    data = models.DateField('Data')
    hora = models.TimeField('Hora')
    voluntario = models.CharField('Voluntário', max_length=150)
    local = models.CharField('Local', max_length=200)
    publicado = models.BooleanField('Publicado no aplicativo', default=True)

    class Meta:
        verbose_name = 'Registro de voluntário'
        verbose_name_plural = 'Registros de voluntários'
        ordering = ('data', 'hora', 'pk')
        indexes = [models.Index(fields=['igreja', 'data', 'hora'], name='voluntario_igreja_data_idx')]

    def __str__(self):
        return f'{self.data:%d/%m/%Y} {self.hora:%H:%M} - {self.voluntario}'
