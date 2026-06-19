from django.urls import path
from . import views

app_name = 'notificaciones'

urlpatterns = [
    path('', views.notificacion_list, name='notificacion_list'),
    path('<int:pk>/leida/', views.marcar_leida, name='marcar_leida'),
    path('marcar-todas/', views.marcar_todas_leidas, name='marcar_todas_leidas'),
    path('generar/', views.generar_alertas_view, name='generar_alertas'),
    path('configuracion/', views.configuracion_alertas, name='configuracion_alertas'),
    # Push notifications
    path('push/subscribe/', views.push_subscribe, name='push_subscribe'),
    path('push/unsubscribe/', views.push_unsubscribe, name='push_unsubscribe'),
]
