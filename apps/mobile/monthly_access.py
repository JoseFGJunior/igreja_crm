"""Acessos por recurso e mês, sempre a partir do queryset da igreja selecionada."""
from datetime import datetime
import unicodedata
from zoneinfo import ZoneInfo

from django.db.models import Case, CharField, Count, F, Q, Value, When
from django.db.models.functions import ExtractMonth
from django.utils import timezone

MONTHS = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
BRASILIA = ZoneInfo('America/Sao_Paulo')
CLICK_RESOURCES = {
    'palavra_dia_clique': 'Palavra do Dia',
    'palavra_dia_whatsapp_clique': 'Compartilhar no WhatsApp',
    'palavra_dia_copiar_clique': 'Copiar para grupo',
}
COLORS = ['#174C78', '#168052', '#E59422', '#7654AC', '#CC4E53', '#148C99',
          '#9B683B', '#5563A2', '#B44280', '#68783D', '#59656E', '#7C493F', '#2987C2', '#A166A8']
NAMES = {
    'palavra do dia': 'Palavra do Dia', 'mensagem do dia': 'Palavra do Dia',
    'inicio': 'Início', 'eventos': 'Eventos', 'mensagens': 'Mensagens',
    'pedidos de oracao': 'Pedidos de oração', 'contribuir': 'Contribuir',
    'sobre a igreja': 'Sobre a igreja', 'contatos': 'Contatos',
    'mais': 'Mais', 'voluntarios': 'Voluntários',
    'compartilhar no whatsapp': 'Compartilhar no WhatsApp', 'copiar para grupo': 'Copiar para grupo',
}


def resource_name(value):
    text = (value or '').strip() or 'Outros recursos'
    normalized = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c))
    return NAMES.get(normalized, text)


def monthly_accesses(acessos, requested_year=None, today=None):
    today = today or timezone.localdate(timezone=BRASILIA)
    years = {today.year}
    years.update(d.year for d in acessos.datetimes('acessado_em', 'year', tzinfo=BRASILIA))
    try:
        year = int(requested_year)
    except (TypeError, ValueError, OverflowError):
        year = today.year
    if year not in years or not 1 <= year <= 9998:
        year = today.year
    start, end = datetime(year, 1, 1, tzinfo=BRASILIA), datetime(year + 1, 1, 1, tzinfo=BRASILIA)
    clicks = acessos.filter(acessado_em__gte=start, acessado_em__lt=end).filter(
        Q(evento='recurso_acessado') | Q(evento__in=CLICK_RESOURCES)
    )
    # The new app logs both the named daily-word click and a generic navigation
    # event. UUID-bearing generic daily-word rows are the redundant copy.
    # Older builds send only generic navigation rows (without UUIDs); keep them.
    clicks = clicks.exclude(
        Q(evento='recurso_acessado', evento_id__isnull=False)
        & (Q(recurso__iexact='Palavra do Dia') | Q(recurso__iexact='Mensagem do dia'))
    )
    resource = Case(*[When(evento=event, then=Value(name)) for event, name in CLICK_RESOURCES.items()],
                    default=F('recurso'), output_field=CharField())
    rows = (clicks.order_by().annotate(mes=ExtractMonth('acessado_em', tzinfo=BRASILIA), nome_recurso=resource)
            .values('mes', 'nome_recurso').annotate(total=Count('id')).order_by('mes', 'nome_recurso'))
    grouped = {}
    for row in rows:
        name = resource_name(row['nome_recurso'])
        grouped.setdefault(name, [0] * 12)[row['mes'] - 1] += row['total']
    series = [{'nome': name, 'valores': values, 'total': sum(values)} for name, values in grouped.items()]
    series.sort(key=lambda item: (-item['total'], item['nome'].casefold()))
    for index, item in enumerate(series):
        item['cor'] = COLORS[index % len(COLORS)]
    totals = [sum(item['valores'][month] for item in series) for month in range(12)]
    return {'ano': year, 'anos': sorted(years, reverse=True), 'meses': MONTHS,
            'series': series, 'totais_mensais': totals, 'total': sum(totals)}
