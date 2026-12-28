from django.apps import AppConfig


class MembrosConfig(AppConfig):
    name = 'apps.membros'

    def ready(self):
        from django.db.models.signals import post_save
        from apps.igrejas.models import Igreja
        from .grupo_defaults import criar_grupos_padrao
        post_save.connect(criar_grupos_padrao, sender=Igreja, dispatch_uid='membros.grupos_padrao_igreja')
