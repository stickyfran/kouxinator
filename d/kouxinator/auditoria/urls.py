from django.urls import path
from . import views

app_name = 'auditoria'

urlpatterns = [
    path('', views.auditoria_list, name='auditoria_list'),
    path('<int:pk>/', views.auditoria_detail, name='auditoria_detail'),
    path('exportar/', views.auditoria_export, name='auditoria_export'),
]
