from django.urls import path
from . import sessao_views as views
app_name='sessoes'
urlpatterns=[
    path('',views.list_sessions,name='list'),
    path('nova/',views.edit_session,name='create'),
    path('<int:pk>/',views.detail,name='detail'),
    path('<int:pk>/editar/',views.edit_session,name='edit'),
    path('<int:pk>/pauta/pdf/',views.agenda_pdf,name='agenda_pdf'),
    path('<int:pk>/ata/importar/',views.upload_minutes,name='import'),
    path('<int:pk>/ata/nova/',views.edit_minutes,name='new_minutes'),
    path('<int:pk>/ata/<int:version_id>/editar/',views.edit_minutes,name='edit_minutes'),
    path('<int:pk>/ata/<int:version_id>/gerar-pdf/',views.minutes_pdf,name='generate_pdf'),
    path('<int:pk>/ata/<int:version_id>/aprovar/',views.approve_minutes,name='approve'),
    path('<int:pk>/ata/historico/',views.history,name='history'),
    path('<int:pk>/documentos/<int:doc_id>/visualizar/',views.document_view,name='document'),
    path('<int:pk>/documentos/<int:doc_id>/download/',views.document_view,{'download':True},name='download'),
    path('<int:pk>/situacao/',views.change_status,name='status'),
]
