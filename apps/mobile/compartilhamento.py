"""Mensagem pronta para compartilhar, sempre com os contatos do próprio tenant."""
from urllib.parse import quote, urlencode

from apps.portal.models import ConfiguracaoSiteIgreja

ASSINATURA = 'att. Pr.Junior seu servo.'


def instagram_da_igreja(config):
    if config.igreja.instagram.strip():
        return config.igreja.instagram.strip()
    if config.instagram.strip():
        return config.instagram.strip()
    # Compatibilidade com igrejas que já cadastraram sua rede social no portal.
    return (ConfiguracaoSiteIgreja.objects.filter(igreja_id=config.igreja_id)
            .values_list('instagram', flat=True).first() or '').strip()


def dados_compartilhamento(config, palavra):
    instagram = instagram_da_igreja(config)
    partes = [
        f'*Palavra do Dia · {palavra.data:%d/%m/%Y}*',
        f'*{palavra.titulo}*',
        f'“{palavra.texto_biblico}”\n{palavra.referencia_biblica}',
    ]
    if palavra.reflexao:
        partes.append(palavra.reflexao)
    if palavra.aplicacao:
        partes.append('*Para viver hoje*\n' + palavra.aplicacao)
    if palavra.oracao:
        partes.append('*Uma oração*\n' + palavra.oracao)
    partes.append(ASSINATURA)
    partes.append(config.igreja.nome)
    if instagram:
        partes.append('Instagram da igreja: ' + instagram)
    metadata = getattr(palavra, 'metadados_publicos', {})
    if metadata.get('creditos'):
        partes.append(metadata['creditos'])
    if metadata.get('licenca'):
        partes.append(metadata['licenca'])
    pedido_oracao_url = 'https://eloperfeito.net.br/app/?' + urlencode({'tenant': config.igreja.slug.lower(), 'screen': 'oracao'})
    partes.append('Adicione seu pedido de oração:\n' + pedido_oracao_url)
    texto = '\n\n'.join(partes)
    return {'texto': texto, 'whatsapp_url': 'https://wa.me/?text=' + quote(texto, safe=''),
            'instagram': instagram, 'igreja': config.igreja.nome, 'assinatura': ASSINATURA, 'pedido_oracao_url': pedido_oracao_url}
