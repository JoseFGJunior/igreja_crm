from django.urls import path,include
from django.views.generic import RedirectView

from apps.mobile.ebd_presenca import encontros_ebd, chamada_ebd
from apps.mobile.ebd_dashboard import gestao_ebd, aluno_ebd
from .aniversarios import aniversarios_compartilhar, aniversario_cartao
from .views import dashboard_view
from .views import exportar_faixa_etaria_excel_view
from .views import exportar_visitantes_excel_view
from .views import home_view
from .views import selecionar_igreja_view
from .views import aniversario_mensagem_view


urlpatterns = [
    path('secretaria/sessoes/',include('apps.core.sessao_urls')),
    path('secretaria/aniversariantes/', aniversarios_compartilhar, name='aniversarios_compartilhar'),
    path('secretaria/aniversariantes/cartao/', aniversario_cartao, name='aniversario_cartao'),
    path('secretaria/gestao-ebd/encontros/', encontros_ebd, name='encontros_ebd'),
    path('secretaria/gestao-ebd/encontros/<int:encontro_id>/', chamada_ebd, name='chamada_ebd'),
    path('secretaria/gestao-ebd/', gestao_ebd, name='gestao_ebd'),
    path('secretaria/gestao-ebd/alunos/<int:aluno_id>/', aluno_ebd, name='aluno_ebd'),

    path('', RedirectView.as_view(pattern_name='login', permanent=False), name='home'),

    path(
        'dashboard/',
        dashboard_view,
        name='dashboard'
    ),

    path(
        'selecionar-igreja/',
        selecionar_igreja_view,
        name='selecionar_igreja'
    ),

    path(
        'dashboard/aniversariantes/mensagem/',
        aniversario_mensagem_view,
        name='aniversario_mensagem'
    ),

    path(
        'membros/faixa-etaria/excel/',
        exportar_faixa_etaria_excel_view,
        name='exportar_faixa_etaria_excel'
    ),

    path(
        'membros/visitantes/excel/',
        exportar_visitantes_excel_view,
        name='exportar_visitantes_excel'
    ),

]
