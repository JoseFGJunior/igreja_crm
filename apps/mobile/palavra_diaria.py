"""Seleção pelo calendário: leituras não avançam a sequência."""
from types import SimpleNamespace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from .models import MensagemBiblicaDiaria

# Marco comum e imutável: novas igrejas entram no dia atual do mesmo ciclo.
INICIO_CICLO = date(2026, 12, 10)
TOTAL_MENSAGENS = 1095
CREDITOS = ('Bíblia Livre © 2018 Diego Santos, Mario Sérgio e Marco Teles. '
            'CC BY 3.0 Brasil. Texto bíblico sem alterações; reflexão e oração: Elo Perfeito.')
FONTE = 'https://ebible.org/porbr2018/'
LICENCA = 'https://creativecommons.org/licenses/by/3.0/br/'


def hoje_brasilia():
    return timezone.localdate(timezone=ZoneInfo('America/Sao_Paulo'))


def ordem_do_dia(inicio, hoje):
    return max(0, (hoje - inicio).days) % TOTAL_MENSAGENS + 1


def palavra_publica(config, hoje=None):
    hoje = hoje or hoje_brasilia()
    # A Palavra do Dia pública é global; datas e publicações locais não a substituem.
    ordem = ordem_do_dia(INICIO_CICLO, hoje)
    mensagem = MensagemBiblicaDiaria.objects.filter(ordem=ordem).first()
    if mensagem is None:
        return None
    return SimpleNamespace(
        id=mensagem.pk, igreja_id=config.igreja_id, data=hoje,
        titulo=mensagem.titulo, referencia_biblica=mensagem.referencia_biblica,
        texto_biblico=mensagem.texto_biblico, reflexao=mensagem.reflexao,
        aplicacao=mensagem.aplicacao, oracao=mensagem.oracao, imagem=None,
        metadados_publicos={'origem': 'automatica', 'tema': mensagem.tema,
                            'proxima_atualizacao': datetime.combine(hoje + timedelta(days=1), time.min, tzinfo=ZoneInfo('America/Sao_Paulo')).isoformat(),
                            'ordem_ciclo': ordem, 'total_ciclo': TOTAL_MENSAGENS,
                            'traducao': 'Bíblia Livre', 'creditos': CREDITOS,
                            'fonte': FONTE, 'licenca': LICENCA},
    )
