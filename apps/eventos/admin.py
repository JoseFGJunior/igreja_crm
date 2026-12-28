from django.contrib import admin

from apps.eventos.models import Evento


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ('id', 'igreja', 'titulo', 'data', 'hora_inicio', 'categoria', 'local', 'dirigente', 'pregador', 'aprovacao_pastor', 'pagamento_taxa_confirmado', 'status_publicacao')
    list_filter = ('igreja', 'categoria', 'data', 'aprovacao_pastor', 'pagamento_taxa_confirmado')
    readonly_fields = ('dispensado_confirmacoes', 'status_publicacao')
    search_fields = ('titulo', 'descricao', 'observacoes', 'local', 'dirigente', 'pregador')
    date_hierarchy = 'data'
