import hashlib
import time
from datetime import timedelta

from django.core.cache import cache
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.mobile.views import _configuracao_ativa, cors_api
from .models import RegistroVoluntario


@cors_api
@require_safe
def voluntarios_publicos(request):
    allowed = {'tenant', 'periodo', 'page'}
    if set(request.GET) - allowed or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return JsonResponse({'detail': 'Parâmetros inválidos.'}, status=400)
    tenant = request.GET.get('tenant', '').strip()
    periodo = request.GET.get('periodo', 'semana')
    if not tenant or len(tenant) > 50 or periodo not in ('semana', 'mes'):
        return JsonResponse({'detail': 'Informe tenant e periodo=semana ou mes.'}, status=400)
    try:
        page_number = int(request.GET.get('page', '1'))
        if page_number < 1:
            raise ValueError
    except ValueError:
        return JsonResponse({'detail': 'Página inválida.'}, status=400)
    # Bound work and response size. REMOTE_ADDR is trusted instead of forwarded headers.
    address = request.META.get('REMOTE_ADDR', '')
    digest = hashlib.sha256(address.encode()).hexdigest()
    key = f'voluntarios-public:{digest}:{int(time.time()) // 60}'
    if cache.add(key, 1, timeout=65):
        count = 1
    else:
        try:
            count = cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=65)
            count = 1
    if count > 120:
        response = JsonResponse({'detail': 'Muitas consultas. Tente novamente em um minuto.'}, status=429)
        response['Retry-After'] = '60'
        return response
    config = _configuracao_ativa(tenant)
    if config is None:
        return JsonResponse({'detail': 'Igreja não disponível no aplicativo.'}, status=404)
    # Igreja has no separate timezone setting; use the project's active timezone.
    hoje = timezone.localdate()
    if periodo == 'semana':
        inicio = hoje - timedelta(days=hoje.weekday())
        fim = inicio + timedelta(days=6)
    else:
        inicio = hoje.replace(day=1)
        fim = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    registros = RegistroVoluntario.objects.filter(
        igreja=config.igreja, publicado=True, data__range=(inicio, fim),
    )
    paginator = Paginator(registros, 100)
    if page_number > paginator.num_pages:
        return JsonResponse({'detail': 'Página não encontrada.'}, status=404)
    page = paginator.page(page_number)
    response = JsonResponse({
        'periodo': periodo, 'total': paginator.count,
        'proxima_pagina': page.next_page_number() if page.has_next() else None,
        'registros': [{'data': item.data.isoformat(), 'hora': item.hora.strftime('%H:%M'),
                       'voluntario': item.voluntario, 'local': item.local} for item in page],
    })
    response['Cache-Control'] = 'no-store'
    response['Access-Control-Allow-Methods'] = 'GET, HEAD, OPTIONS'
    return response
