from django.contrib import admin
from django.core.exceptions import PermissionDenied
from .models import ContagemArrecadacao

from apps.financeiro.models import CategoriaFinanceira
from apps.financeiro.models import LancamentoFinanceiro
from apps.financeiro.models import FechamentoFinanceiroMensal


@admin.register(CategoriaFinanceira)
class CategoriaFinanceiraAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'igreja',
        'nome',
        'tipo',
        'ativa',
    )
    list_filter = (
        'igreja',
        'tipo',
        'ativa',
    )
    search_fields = (
        'nome',
        'igreja__nome',
    )


@admin.register(LancamentoFinanceiro)
class LancamentoFinanceiroAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'igreja',
        'data_emissao',
        'data',
        'data_pagamento',
        'tipo',
        'categoria',
        'descricao',
        'valor',
        'forma_pagamento',
        'membro',
    )
    list_filter = (
        'igreja',
        'tipo',
        'categoria',
        'forma_pagamento',
        'data_emissao',
        'data',
        'data_pagamento',
    )
    search_fields = (
        'descricao',
        'observacao',
        'membro__nome',
        'categoria__nome',
    )
    date_hierarchy = 'data'

    def has_change_permission(self, request, obj=None):
        return not (obj and hasattr(obj, 'contagem_arrecadacao')) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and hasattr(obj, 'contagem_arrecadacao')) and super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if queryset.filter(contagem_arrecadacao__isnull=False).exists():
            raise PermissionDenied('Cancele a contagem para estornar a entrada vinculada.')
        super().delete_queryset(request, queryset)


@admin.register(FechamentoFinanceiroMensal)
class FechamentoFinanceiroMensalAdmin(admin.ModelAdmin):
    list_display = ('igreja', 'competencia', 'status', 'saldo_inicial', 'total_receitas', 'total_despesas', 'saldo_final', 'fechado_em')
    list_filter = ('igreja', 'status', 'competencia')
    date_hierarchy = 'competencia'


@admin.register(ContagemArrecadacao)
class ContagemArrecadacaoAdmin(admin.ModelAdmin):
    list_display = ('id', 'igreja', 'data_arrecadacao', 'conferido_por', 'valor_total', 'status')
    list_filter = ('igreja', 'status', 'data_arrecadacao')
    search_fields = ('conferido_por', 'responsavel_nome')
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
