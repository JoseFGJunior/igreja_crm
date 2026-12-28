NOMES_PADRAO = ('Homens', 'Mulheres', 'Crianças', 'Jovens', 'Boa Idade')

def criar_grupos_padrao(sender, instance, created, raw=False, using='default', **kwargs):
    if created and not raw:
        from .models import GrupoMembro
        GrupoMembro.objects.using(using).bulk_create([GrupoMembro(igreja_id=instance.pk,nome=nome) for nome in NOMES_PADRAO],ignore_conflicts=True)
