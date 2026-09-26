"""
URL configuration for koux_flexible project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from django.contrib.auth import views as auth_views
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.views.decorators.cache import cache_page


@cache_page(300)
def pwa_manifest(request):
    """Dynamic PWA manifest — uses custom favicon if configured."""
    from produccion.models import ConfiguracionSistema
    config = ConfiguracionSistema.get_solo()
    name = config.nombre_app or 'Koux Flexible'

    if config.favicon:
        icon_url = config.favicon.url
        icons = [
            {"src": icon_url, "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": icon_url, "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": icon_url, "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": icon_url, "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]
    else:
        icons = [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]

    manifest = {
        "name": name,
        "short_name": name[:12],
        "description": "Sistema de gestión de producción, ventas y fiscal",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#4f46e5",
        "orientation": "any",
        "icons": icons,
        "shortcuts": [
            {
                "name": "Nueva Venta",
                "short_name": "Vender",
                "description": "Crear una venta rápida",
                "url": "/ventas/venta-rapida/",
                "icons": [
                    {
                        "src": icon_url if config.favicon else "/static/icons/icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                    }
                ],
            },
            {
                "name": "Ver Stock",
                "short_name": "Stock",
                "description": "Consultar stock disponible",
                "url": "/produccion/modelos/",
                "icons": [
                    {
                        "src": icon_url if config.favicon else "/static/icons/icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                    }
                ],
            },
            {
                "name": "Dashboard",
                "short_name": "Dashboard",
                "description": "Panel principal de ventas",
                "url": "/ventas/dashboard/",
                "icons": [
                    {
                        "src": icon_url if config.favicon else "/static/icons/icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                    }
                ],
            },
        ],
    }
    return JsonResponse(manifest, content_type='application/manifest+json')


urlpatterns = [
    path('admin/', admin.site.urls),
    path('manifest.json', pwa_manifest, name='pwa_manifest'),
    path('produccion/', include('produccion.urls')),
    path('ventas/', include('ventas.urls')),
    path('reportes/', include('ventas.report_urls')),
    path('auditoria/', include('auditoria.urls')),
    path('notificaciones/', include('notificaciones.urls')),
    path('fiscal/', include('fiscal.urls')),
    path('chat/', include('chat_center.urls')),
    path('usuarios/', include('koux_flexible.user_urls')),
    path('api/', include('integrations.urls')),
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('', lambda request: redirect('ventas:dashboard')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
