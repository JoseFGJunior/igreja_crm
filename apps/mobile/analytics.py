"""Eventos de interação da Palavra do Dia, sem dados de destinatários."""
from django.db.models import Count, Q
from django.utils import timezone

EVENTOS_PALAVRA = {
    'palavra_dia_clique', 'palavra_dia_whatsapp_clique', 'palavra_dia_copiar_clique',
    'palavra_dia_copia_concluida', 'palavra_dia_copia_erro',
    'palavra_dia_compartilhamento_retorno', 'palavra_dia_compartilhamento_cancelado',
    'palavra_dia_compartilhamento_erro',
}


def dados_palavra(dados):
    allowed = {'data_palavra', 'ordem_ciclo', 'referencia', 'origem', 'plataforma', 'modo', 'ocorrido_em'}
    result = {key: value for key, value in dados.items() if key in allowed and (isinstance(value, (str, int)) and not isinstance(value, bool))}
    for key, value in result.items():
        if isinstance(value, str) and len(value) > 255:
            raise ValueError('Dados do evento excedem o limite permitido.')
    return result


def metricas_palavra(acessos):
    definitions = [
        ('palavra_dia_clique', 'Cliques em Palavra do Dia'),
        ('palavra_dia_whatsapp_clique', 'Cliques em compartilhar'),
        ('palavra_dia_copiar_clique', 'Cliques em copiar para grupo'),
        ('palavra_dia_copia_concluida', 'Cópias concluídas'),
    ]
    today = timezone.localdate()
    aggregate = {}
    for event, _ in definitions:
        aggregate[event] = Count('id', filter=Q(evento=event))
        aggregate[event + '_hoje'] = Count('id', filter=Q(evento=event, acessado_em__date=today))
    counts = acessos.aggregate(**aggregate)
    return [{'titulo': title, 'total': counts[event], 'hoje': counts[event + '_hoje']} for event, title in definitions]
