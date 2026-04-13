"""URLs de gestión de usuarios y roles."""
from django.urls import path
from . import user_views as views

app_name = 'usuarios'

urlpatterns = [
    # Usuarios
    path('', views.user_list, name='user_list'),
    path('nuevo/', views.user_create, name='user_create'),
    path('<int:pk>/editar/', views.user_edit, name='user_edit'),
    path('<int:pk>/toggle-activo/', views.user_toggle_active, name='user_toggle_active'),
    # Mi perfil
    path('mi-perfil/', views.mi_perfil, name='mi_perfil'),
    # Roles
    path('roles/', views.rol_list, name='rol_list'),
    path('roles/nuevo/', views.rol_create, name='rol_create'),
    path('roles/<int:pk>/editar/', views.rol_edit, name='rol_edit'),
    path('roles/<int:pk>/eliminar/', views.rol_delete, name='rol_delete'),
]
