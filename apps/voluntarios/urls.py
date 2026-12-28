from django.urls import path
from . import views

urlpatterns = [
    path('', views.listar, name='voluntario_list'),
    path('novo/', views.criar, name='voluntario_create'),
    path('exportar/', views.exportar, name='voluntario_export'),
    path('<int:pk>/editar/', views.editar, name='voluntario_update'),
    path('<int:pk>/excluir/', views.excluir, name='voluntario_delete'),
]
